# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Read-only PowerPoint polling tolerates startup delays without repeating writes."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import render_powerpoint as renderer
from io import BytesIO
from pptx import Presentation


def saved_copy():
    stream = BytesIO()
    Presentation().save(stream)
    return stream.getvalue()


ROUNDTRIP = saved_copy()
_REAL_DEFAULT_STAGE_ROOT = renderer._default_stage_root
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'))
import verify_native_scenes as verifier


class FakeClock:
    def __init__(self):self.value=0
    def monotonic(self):return self.value
    def sleep(self,duration):self.value+=duration


def result(stdout='',stderr='',returncode=0):
    return subprocess.CompletedProcess([],returncode,stdout,stderr)


class PowerPointQueryTests(unittest.TestCase):
    def setUp(self):
        self.clock=FakeClock()
        self.time_patch=patch.multiple(renderer.time,monotonic=self.clock.monotonic,sleep=self.clock.sleep)
        self.time_patch.start();self.addCleanup(self.time_patch.stop)
        self.task=Path('/isolated/native-task-123.pptx').resolve()
        stage_directory=tempfile.TemporaryDirectory()
        self.addCleanup(stage_directory.cleanup)
        default_stage=patch.object(renderer,'_default_stage_root',return_value=Path(stage_directory.name))
        self.default_stage=default_stage.start();self.addCleanup(default_stage.stop)

    def test_default_stage_uses_existing_powerpoint_sandbox_documents(self):
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory)
            documents=home/'Library/Containers/com.microsoft.Powerpoint/Data/Documents'
            documents.mkdir(parents=True)
            with patch.object(renderer.Path,'home',return_value=home):
                expected=documents/'Codex-PowerPoint-Render'
                self.assertEqual(_REAL_DEFAULT_STAGE_ROOT(),expected)

    def test_stage_and_destination_must_not_overlap(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);source=base/'source.pptx';source.write_bytes(b'original')
            with patch.object(renderer,'_executable',side_effect=lambda explicit,names:explicit or names[0]), \
                 patch.object(renderer.subprocess,'run') as run:
                with self.assertRaisesRegex(ValueError,'互相包含'):
                    renderer.render(source,base/'preview',stage_root=base/'preview'/'stage')
                run.assert_not_called()

    def test_subprocess_timeout_then_notfound_then_found_retries_only_query(self):
        calls=[]
        def run(command,**options):
            calls.append((command,options))
            if len(calls)==1:
                self.clock.value+=options['timeout']
                raise subprocess.TimeoutExpired(command,options['timeout'])
            return result('NOTFOUND\n' if len(calls)==2 else 'FOUND\n')
        with patch.object(renderer.subprocess,'run',side_effect=run):
            renderer._wait_for_task_copy('/usr/bin/osascript',self.task,budget=12)
        self.assertEqual(len(calls),3)
        self.assertEqual(calls[0][1]['timeout'],8)
        for command,options in calls:
            self.assertEqual(Path(command[1]).name,'find_powerpoint_presentation.applescript')
            self.assertEqual(command[2:],[str(self.task),self.task.name])
            self.assertFalse(options.get('check',False))
        self.assertLessEqual(self.clock.value,12)

    def test_temporary_appleevent_errors_are_retried(self):
        for code in (-1712,-609,-600):
            with self.subTest(code=code),patch.object(renderer.subprocess,'run',side_effect=[
                result(stderr=f'PowerPoint got an error. ({code})',returncode=1),result('FOUND')]) as run:
                renderer._wait_for_task_copy('/usr/bin/osascript',self.task)
                self.assertEqual(run.call_count,2)

    def test_total_budget_limits_query_timeout_and_reports_unknown_open_state(self):
        timeouts=[]
        def run(command,**options):
            timeouts.append(options['timeout']);self.clock.value+=options['timeout']
            raise subprocess.TimeoutExpired(command,options['timeout'])
        with patch.object(renderer.subprocess,'run',side_effect=run):
            with self.assertRaisesRegex(RuntimeError,'超时或暂时不可用.*无法确认'):
                renderer._wait_for_task_copy('/usr/bin/osascript',self.task,budget=10)
        self.assertEqual(timeouts,[8,1.5])
        self.assertEqual(self.clock.value,10)

    def test_repeated_notfound_has_distinct_failure(self):
        with patch.object(renderer.subprocess,'run',return_value=result('NOTFOUND')) as run:
            with self.assertRaisesRegex(RuntimeError,'未找到已打开的任务副本') as raised:
                renderer._wait_for_task_copy('/usr/bin/osascript',self.task,budget=1)
        self.assertNotIn('无法确认',str(raised.exception))
        self.assertEqual(run.call_count,2)

    def test_real_script_error_and_unknown_output_fail_immediately(self):
        for response,pattern in [
            (result(stderr='Not authorized to send Apple events. (-1743)',returncode=1),'不可重试'),
            (result(''), '无法识别'),(result('UNEXPECTED'), '无法识别')]:
            with self.subTest(response=response),patch.object(renderer.subprocess,'run',return_value=response) as run:
                with self.assertRaisesRegex(RuntimeError,pattern):
                    renderer._wait_for_task_copy('/usr/bin/osascript',self.task)
                self.assertEqual(run.call_count,1)
        self.assertEqual(self.clock.value,0)

    def test_native_open_runs_once_before_readonly_identity_check(self):
        calls=[]
        def run(command,**options):
            calls.append(command)
            if Path(command[1]).name=='open_powerpoint.applescript':
                return result()
            return result('NOTFOUND' if len(calls)==2 else 'FOUND')
        with patch.object(renderer.subprocess,'run',side_effect=run):
            renderer._open_task_copy('/usr/bin/osascript',self.task)
        self.assertEqual([Path(command[1]).name for command in calls],
            ['open_powerpoint.applescript','find_powerpoint_presentation.applescript',
             'find_powerpoint_presentation.applescript'])
        self.assertEqual(calls[0][2:],[str(self.task)])

    def test_native_open_error_or_timeout_is_terminal_without_query_or_reopen(self):
        for failure in (subprocess.CalledProcessError(1,['osascript'],stderr='Open failed (-9074)'),
                        subprocess.TimeoutExpired(['osascript'],35)):
            with self.subTest(failure=type(failure).__name__), \
                 patch.object(renderer.subprocess,'run',side_effect=failure) as run:
                with self.assertRaises(type(failure)):
                    renderer._open_task_copy('/usr/bin/osascript',self.task)
                self.assertEqual(run.call_count,1)
                self.assertEqual(Path(run.call_args.args[0][1]).name,'open_powerpoint.applescript')

    def test_native_scene_verifier_uses_shared_open_for_isolated_copy(self):
        required=[(1,'Base / machined plate'),(3,'Three-electrode cell'),
                  (3,'Potentiostat'),(3,'Potentiostat label')]
        snapshot={f'slide{slide}/{index}':{'name':name}
                  for index,(slide,name) in enumerate(required)}
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);source=base/'source.pptx';source.write_bytes(b'original source')
            output=base/'verify'
            with patch.object(verifier,'_executable',side_effect=lambda explicit,names:explicit or names[0]), \
                 patch.object(verifier,'_default_stage_root',return_value=base/'sandbox-stage'), \
                 patch.object(verifier,'audit',return_value={'errors':[],'slides':[{}]*6}), \
                 patch.object(verifier,'structural_snapshot',return_value=snapshot), \
                 patch.object(verifier,'_open_task_copy',side_effect=RuntimeError('open unavailable')) as opened, \
                 patch.object(verifier.subprocess,'run') as run:
                with self.assertRaisesRegex(RuntimeError,'open unavailable'):
                    verifier.verify(source,output)
            opened.assert_called_once()
            task=opened.call_args.args[1]
            self.assertNotEqual(task,source)
            self.assertEqual(task.parent,(base/'sandbox-stage'/'pages').resolve())
            self.assertEqual(task.read_bytes(),b'original source')
            self.assertEqual(source.read_bytes(),b'original source')
            run.assert_not_called()

    def test_native_scene_verifier_keeps_powerpoint_io_in_container_and_publishes_copies(self):
        required=[(1,'Base / machined plate'),(3,'Three-electrode cell'),
                  (3,'Potentiostat'),(3,'Potentiostat label')]
        snapshot={f'slide{slide}/{index}':{'name':name}
                  for index,(slide,name) in enumerate(required)}
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);source=base/'source.pptx';source.write_bytes(b'original source')
            output=base/'verify';stage=base/'sandbox-stage';pages=stage/'pages'
            pages.mkdir(parents=True);sentinel=pages/'unrelated.txt';sentinel.write_text('keep')
            calls=[]
            def run(command,**options):
                calls.append(command)
                if Path(command[1]).name=='verify_native_scene_edits.applescript':
                    mode=command[2]
                    self.assertEqual(Path(command[3]).parent,pages.resolve())
                    if mode=='read':return result('native state')
                    if mode=='edit':
                        self.assertEqual(Path(command[4]).parent,pages.resolve())
                        Path(command[4]).write_bytes(b'saved native copy')
                    return result('PASS: reversible probe')
                if Path(command[1]).name=='export_powerpoint.applescript':
                    self.assertEqual(Path(command[2]).parent,pages.resolve())
                    self.assertEqual(Path(command[3]).parent,pages.resolve())
                    Path(command[3]).write_bytes(b'PDF');return result('6\n16.115.2\n')
                if command[0]=='pdftoppm':
                    for index in range(1,7):
                        Path(command[-1]+f'-{index}.png').write_bytes(b'PNG')
                    return result()
                self.fail(f'Unexpected command: {command}')
            with patch.object(verifier,'_executable',side_effect=lambda explicit,names:explicit or names[0]), \
                 patch.object(verifier,'_default_stage_root',return_value=stage), \
                 patch.object(verifier,'audit',return_value={'errors':[],'slides':[{}]*6}), \
                 patch.object(verifier,'structural_snapshot',return_value=snapshot), \
                 patch.object(verifier,'compare_structure',return_value=[]), \
                 patch.object(verifier,'_read_state',return_value={'powerpoint_version':'16.115.2'}), \
                 patch.object(verifier,'_open_task_copy') as opened, \
                 patch.object(verifier.subprocess,'run',side_effect=run):
                report=verifier.verify(source,output)
            self.assertEqual(opened.call_count,3)
            self.assertTrue(all(call.args[1].parent==pages.resolve()
                                for call in opened.call_args_list))
            self.assertEqual((output/report['saved_pptx']).read_bytes(),b'saved native copy')
            self.assertEqual((output/'powerpoint-export.pdf').read_bytes(),b'PDF')
            self.assertEqual(len(list(output.glob('edit-task-*.pptx'))),1)
            self.assertEqual(len(list(output.glob('local-task-*.pptx'))),1)
            self.assertEqual(len(list(output.glob('slide-*.png'))),6)
            self.assertEqual(list(pages.iterdir()),[sentinel])
            self.assertEqual(sentinel.read_text(),'keep')
            self.assertEqual(source.read_bytes(),b'original source')

    def test_render_export_occurs_once_after_query_timeout(self):
        calls=[];query_count=0
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.pptx';source.write_bytes(b'original source')
            output=Path(directory)/'preview'
            def run(command,**options):
                nonlocal query_count
                calls.append(command)
                if Path(command[1]).name=='open_powerpoint.applescript':return result()
                if Path(command[1]).name=='find_powerpoint_presentation.applescript':
                    query_count+=1
                    if query_count==1:
                        self.clock.value+=options['timeout']
                        raise subprocess.TimeoutExpired(command,options['timeout'])
                    return result('FOUND')
                if Path(command[1]).name=='export_powerpoint.applescript':
                    Path(command[3]).write_bytes(b'PDF')
                    if command[4]:Path(command[4]).write_bytes(ROUNDTRIP)
                    return result('1\n16.103\n')
                if command[0]=='pdftoppm':
                    Path(command[-1]+'-1.png').write_bytes(b'PNG')
                    return result()
                self.fail(f'Unexpected command: {command}')
            with patch.object(renderer,'_executable',side_effect=lambda explicit,names:explicit or names[0]), \
                 patch.object(renderer.subprocess,'run',side_effect=run):
                manifest=renderer.render(source,output,roundtrip=True)
            self.assertTrue(manifest['powerpoint_saved_roundtrip'])
            self.assertEqual(source.read_bytes(),b'original source')
            self.assertTrue((output/'powerpoint-roundtrip.pptx').is_file())
            self.assertEqual(sum(Path(command[1]).name=='open_powerpoint.applescript'
                                 for command in calls),1)
            self.assertEqual(sum(len(command)>1 and Path(command[1]).name=='export_powerpoint.applescript'
                                 for command in calls),1)
            self.assertEqual(query_count,2)
            # An existing destination is rejected before any further API call.
            with patch.object(renderer.subprocess,'run') as run:
                with self.assertRaises((ValueError,FileExistsError)):
                    renderer.render(source,output)
                run.assert_not_called()

    def test_export_timeout_is_not_retried_and_isolated_task_copy_is_retained(self):
        calls=[]
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);source=base/'source.pptx';source.write_bytes(b'original source')
            output=base/'preview'
            def run(command,**options):
                calls.append(command)
                if Path(command[1]).name=='open_powerpoint.applescript':return result()
                if Path(command[1]).name=='find_powerpoint_presentation.applescript':
                    return result('FOUND')
                if Path(command[1]).name=='export_powerpoint.applescript':
                    raise subprocess.TimeoutExpired(command,options['timeout'])
                self.fail(f'Unexpected command after export failure: {command}')
            with patch.object(renderer,'_executable',side_effect=lambda explicit,names:explicit or names[0]), \
                 patch.object(renderer.subprocess,'run',side_effect=run):
                with self.assertRaisesRegex(RuntimeError,'未完成') as raised:
                    renderer.render(source,output)
            exports=[command for command in calls if len(command)>1 and
                     Path(command[1]).name=='export_powerpoint.applescript']
            self.assertEqual(len(exports),1)
            message=str(raised.exception)
            retained=Path(message.split('任务副本保留在：',1)[1].splitlines()[0])
            stage=Path(message.split('PowerPoint 固定暂存目录：',1)[1].splitlines()[0])
            self.assertTrue(retained.is_file())
            self.assertEqual(retained.parent,stage)
            self.assertTrue(stage.is_dir())
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(),b'original source')

    def test_powerpoint_writes_to_one_stable_folder_across_output_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory);source=base/'source.pptx';source.write_bytes(b'original source')
            stage_root=base/'approved-powerpoint-folder'
            (stage_root/'pages').mkdir(parents=True)
            sentinel=stage_root/'pages'/'unrelated.txt';sentinel.write_text('keep me')
            calls=[]
            def run(command,**options):
                calls.append(command)
                script=Path(command[1]).name if len(command)>1 else ''
                if script=='open_powerpoint.applescript':return result()
                if script=='find_powerpoint_presentation.applescript':return result('FOUND')
                if script=='export_powerpoint.applescript':
                    Path(command[3]).write_bytes(b'PDF')
                    return result('1\n16.115.2\n')
                if command[0]=='pdftoppm':
                    Path(command[-1]+'-1.png').write_bytes(b'PNG')
                    return result()
                self.fail(f'Unexpected command: {command}')
            with patch.object(renderer,'_executable',side_effect=lambda explicit,names:explicit or names[0]), \
                 patch.object(renderer.subprocess,'run',side_effect=run):
                first=renderer.render(source,base/'preview-a',stage_root=stage_root)
                second=renderer.render(source,base/'preview-b',stage_root=stage_root)
            exports=[command for command in calls
                     if len(command)>1 and Path(command[1]).name=='export_powerpoint.applescript']
            opens=[command for command in calls
                   if len(command)>1 and Path(command[1]).name=='open_powerpoint.applescript']
            self.assertEqual(len(exports),2)
            self.assertEqual(len(opens),2)
            self.assertTrue(all(Path(command[2]).parent.resolve()==stage_root.resolve()/'pages'
                                for command in opens))
            self.assertTrue(all(Path(command[3]).parent.resolve()==stage_root.resolve()/'pages'
                                for command in exports))
            self.assertTrue((base/'preview-a'/'slide-1.png').is_file())
            self.assertTrue((base/'preview-b'/'slide-1.png').is_file())
            self.assertEqual(first['powerpoint_version'],'16.115.2')
            self.assertEqual(second['powerpoint_version'],'16.115.2')
            self.assertEqual(list((stage_root/'pages').iterdir()),[sentinel])
            self.assertEqual(sentinel.read_text(),'keep me')
            self.assertEqual(source.read_bytes(),b'original source')

    def test_post_export_failures_retain_pdf_roundtrip_and_report_paths(self):
        for failure in ('return_lines','rasterize','publish'):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as directory:
                base=Path(directory);source=base/'source.pptx';source.write_bytes(b'original source')
                output=base/'preview';exports=[]
                def run(command,**options):
                    if Path(command[1]).name=='open_powerpoint.applescript':return result()
                    if Path(command[1]).name=='find_powerpoint_presentation.applescript':
                        return result('FOUND')
                    if Path(command[1]).name=='export_powerpoint.applescript':
                        exports.append(command)
                        Path(command[3]).write_bytes(b'PDF')
                        Path(command[4]).write_bytes(ROUNDTRIP)
                        return result('malformed output' if failure=='return_lines' else '1\n16.115.2\n')
                    if command[0]=='pdftoppm':
                        if failure=='rasterize':
                            raise subprocess.CalledProcessError(1,command,stderr='PDF rasterization failed')
                        Path(command[-1]+'-1.png').write_bytes(b'PNG');return result()
                    self.fail(f'Unexpected command: {command}')
                def publish(staged,destination):
                    self.assertEqual(failure,'publish')
                    raise FileExistsError('Destination changed during export')
                with patch.object(renderer,'_executable',side_effect=lambda explicit,names:explicit or names[0]), \
                     patch.object(renderer.subprocess,'run',side_effect=run), \
                     patch.object(renderer,'_publish',side_effect=publish):
                    with self.assertRaisesRegex(RuntimeError,'命令已返回') as raised:
                        renderer.render(source,output,roundtrip=True)
                self.assertEqual(len(exports),1)
                pdf=Path(exports[0][3]);saved=Path(exports[0][4])
                self.assertEqual(pdf.read_bytes(),b'PDF')
                self.assertEqual(saved.read_bytes(),ROUNDTRIP)
                self.assertIn(str(pdf.parent),str(raised.exception))
                self.assertFalse(output.exists())
                self.assertEqual(source.read_bytes(),b'original source')


if __name__=='__main__':unittest.main()
