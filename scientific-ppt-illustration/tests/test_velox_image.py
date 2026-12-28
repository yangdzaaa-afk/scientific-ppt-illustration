"""Entirely synthetic arrays. Nothing here is based on a laboratory specimen."""
import io,json,subprocess,sys
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import pytest

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
from velox_image import request,inspect
from scientific_ppt import run_request

Q="把这份 EMD 显微图放进 PPT，加 12 nm 可编辑比例尺"
Q2="Add a 12 nm scale bar to dataset /Data/Image/one/Data, frame 2 in PowerPoint"


def fixture(path, *, multiple=False, frames=2, unit="m", pitch=True, detector="HAADF", alternate=None, shape=(37,73)):
    import h5py,numpy as np
    yy,xx=np.indices(shape)
    arr=np.stack([(xx*97+yy*491+i*5731-16000).astype(np.int16) for i in range(frames)],axis=2)
    with h5py.File(path,"w") as f:
        f["Version"]=[json.dumps({"format":"Velox","version":7}).encode()]
        for group_index,g in enumerate(("one","two") if multiple else ("one",)):
            group=f.create_group("Data/Image/"+g);group["Data"]=arr+group_index
            m=np.zeros((1024,frames),dtype='uint8')
            for i in range(frames):
                b={"AcquisitionUnit":"Image","ImageSize":{"width":shape[1],"height":shape[0]},"Detector":detector,"PixelUnitX":unit,"PixelUnitY":"nm","PixelSize":{"width":str((i+1)*1e-9),"height":str(3*(i+1))}}
                if not pitch:del b["PixelSize"]["height"]
                md={"BinaryResult":b,"Stage":{},"Acquisition":{"AcquisitionStartDatetime":{"DateTime":"1"}}}
                if alternate:alternate(md)
                raw=json.dumps(md).encode();m[:len(raw),i]=np.frombuffer(raw,"u1")
            group["Metadata"]=m
    return arr


def test_unified_native_emd_and_reversible_raster(tmp_path):
    pytest.importorskip("h5py")
    import numpy as np
    from PIL import Image
    from pptx import Presentation
    p=tmp_path/"source.emd";arr=fixture(p,multiple=True);src=sha256(p.read_bytes()).hexdigest()
    d=tmp_path/"result";cli=[sys.executable,str(SCRIPTS/"scientific_ppt.py"),"--brief","--request",Q2,"--source",str(p)]
    discovery=json.loads(subprocess.check_output(cli));assert discovery["source_binding"]["parameters"]["pixel_nm_xy"]==[2,6]
    st=subprocess.run(cli+["--execute","--output",str(d)],capture_output=True,text=True);assert st.returncode==0,st.stdout+st.stderr
    report=json.loads((d/"measurements.json").read_text());assert report["dataset_path"]=="/Data/Image/one/Data"
    assert report["metadata_column_zero_based"]==1 and report["metadata_path"]=="/Data/Image/one/Metadata"
    assert report["source_sha256"]==sha256(p.read_bytes()).hexdigest()==src
    assert report["frame_bytes_sha256_c_order"]==sha256(arr[:,:,1].tobytes()).hexdigest()
    img,bar,label,note=Presentation(d/"microscopy.pptx").slides[0].shapes
    assert abs(bar.width/img.width*73*2-12)<.0001 and abs(img.width/img.height-(73*2)/(37*6))<1e-6
    assert label.text=="12 nm" and "32768" in note.text and bar.auto_shape_type==1
    with Image.open(io.BytesIO(img.image.blob)) as im:assert np.array_equal(np.asarray(im,dtype=np.int32)-32768,arr[:,:,1])
    with ZipFile(d/"microscopy.pptx") as z:assert len([k for k in z.namelist() if k.startswith('ppt/media/')])==1


def test_multigroup_multiframe_and_source_selection_fail_closed(tmp_path):
    pytest.importorskip("h5py")
    p=tmp_path/"source.emd";fixture(p,multiple=True)
    for i,q in enumerate([Q,Q+"，数据集 /Data/Image/one/Data",Q2.replace("frame 2","frame 3"),Q2+" and frame 1",
                          Q2.replace("frame 2","frames 1 and 2"),Q2.replace('/one/','/other/'),Q2+" and normalize contrast",Q2.replace("12 nm","-12 nm")]):
        dst=tmp_path/f"no{i}";assert run_request(q,sources=[p],destination=dst)["status"]=="needs_input" and not dst.exists()
    for i,files in enumerate([[],[p,p]]):
        dst=tmp_path/f"input{i}";assert run_request(Q,sources=files,destination=dst)["status"]=="needs_input" and not dst.exists()


@pytest.mark.parametrize("kw",[{"unit":"pixels"},{"pitch":False},{"alternate":lambda m:m["BinaryResult"]["ImageSize"].update(width=999)},
    {"alternate":lambda m:m["BinaryResult"].update(AcquisitionUnit="ElementalMap")},{"alternate":lambda m:m.update(Optics={"ProjectorMode":"Diffraction"})},{"detector":"Super-X EDS"},{"detector":"unidentified"},
    {"alternate":lambda m:m["BinaryResult"]["PixelSize"].update(width="-0.001")}])
def test_invalid_calibration_or_modality_refuses(tmp_path,kw):
    pytest.importorskip("h5py");p=tmp_path/"source.emd";fixture(p,frames=1,**kw);dst=tmp_path/"none"
    assert run_request(Q,sources=[p],destination=dst)["status"]=="needs_input" and not dst.exists()


def test_explicit_window_does_not_silently_equalize_or_clip_source(tmp_path):
    pytest.importorskip("h5py")
    import numpy as np
    from PIL import Image
    from pptx import Presentation
    p=tmp_path/'source.emd';arr=fixture(p,frames=1)[:,:,0].astype(np.int32)
    d=tmp_path/"result";assert run_request(Q+"，显示窗 [-1000, 2000]",sources=[p],destination=d)["status"]=="succeeded"
    r=json.loads((d/"measurements.json").read_text());assert r["pixels_clipped_low_high"]==[(arr< -1000).sum(),(arr>2000).sum()]
    img=Presentation(d/'microscopy.pptx').slides[0].shapes[0]
    assert np.array_equal(np.asarray(Image.open(io.BytesIO(img.image.blob))),((np.clip(arr,-1000,2000)+1000)*255+1500)//3000)


def test_hdf_dataset_boundaries_and_dependency_message(tmp_path,monkeypatch):
    import builtins
    imp=builtins.__import__
    def guarded(name,*a,**k):
        if name=="h5py":raise ImportError("not installed")
        return imp(name,*a,**k)
    monkeypatch.setattr(builtins,"__import__",guarded)
    with pytest.raises(ValueError,match="Optional h5py"):inspect(tmp_path/"x.emd",{})
    assert request("Change slide title to EMD horizontal scale bar",attached=True) is None


def test_acquisition_binding_spectral_derivatives_and_per_frame_metadata(tmp_path):
    h5=pytest.importorskip("h5py")
    import numpy as np
    def add_operation(f,typ="StemInputOperation",target="/Data/Image/one"):
        node=f.require_group("Operations/"+typ)
        node["unit"]=[json.dumps({"dataPath":target,"detector":"HAADF"}).encode()]
    for i,kind in enumerate(("mixed-no-selected","empty-spectrum-only","derived","unproven","bad-meta","duplicate-meta","wrong-format","link")):
        p=tmp_path/f"in{i}.emd";fixture(p,frames=1);explicit=True
        with h5.File(p,"a") as f:
            if kind=="mixed-no-selected": f.create_group("Data/SpectrumImage");add_operation(f);explicit=False
            if kind=="empty-spectrum-only":f.move("Data/Image","Data/SpectrumImage")
            if kind=="derived":add_operation(f,"ImageQuantificationOperation")
            if kind=="unproven":add_operation(f,target="/Data/Image/different")
            if kind=="wrong-format":del f["Version"];f["Version"]=[b'{"format":"NCEM"}']
            if kind=="link":f.move("Data/Image/one/Data","data_elsewhere");f["Data/Image/one/Data"]=h5.SoftLink("/data_elsewhere")
            if kind in ("bad-meta","duplicate-meta"):
                m=f["Data/Image/one/Metadata"]
                if kind=="bad-meta":del f["Data/Image/one/Metadata"];f["Data/Image/one/Metadata"]=np.zeros((1024,2),np.uint8)
                else:
                    raw=b'{"BinaryResult": {}, "BinaryResult": {}}';m[:,0]=0;m[:len(raw),0]=np.frombuffer(raw,"u1")
        dst=tmp_path/f"no-{i}";q=Q2.replace('frame 2','frame 1') if explicit else Q
        assert run_request(q,sources=[p],destination=dst)["status"]=="needs_input" and not dst.exists()


def _camera_fixture(path, *, shape=(37,73), fault=None, factor=2, frames=1):
    import h5py
    def evidence(md):
        b=md["BinaryResult"]; rows,cols=shape
        b.update(AcquisitionUnit="CameraImage",DetectorIndex="7",PixelUnitY="m",
                 ImageSize={"width":cols*factor,"height":rows*factor})
        b["PixelSize"]["height"]=str(float(b["PixelSize"]["height"])*1e-9)
        b["Offset"]={"x":-cols*float(b["PixelSize"]["width"])/2,
                     "y":-rows*float(b["PixelSize"]["height"])/2}
        d={"DetectorType":"ImagingDetector","DetectorName":b["Detector"],
           "ReadOutArea":{"left":0,"top":0,"right":cols,"bottom":rows},
           "Binning":{"width":str(factor),"height":str(factor)}}
        md["Detectors"]={"Detector-7":d,"Detector-3":{"DetectorName":"unselected","DetectorType":"ImagingDetector"}}
        if fault:fault(b,d,md)
    a=fixture(path,detector="BM-Ceta",shape=shape,alternate=evidence,frames=frames)
    with h5py.File(path,"a") as f:
        f["Operations/CameraInputOperation/source"]=[b'{"dataPath":"/Data/Image/one","cameraName":"Ceta"}']
    return a


def _calibrated_tiff(path,plane,*,pitch=(1e-9,3e-9),det='BM-Ceta',index='7',ts='1970-01-01T00:00:01Z',
                     mode='signed',rotation=1,fei=True):
    import numpy as np
    from PIL import TiffImagePlugin
    plane=plane.astype(np.int32)
    # Calibration metadata and samples are created independently of the metadata in the candidate EMD.
    ifd=TiffImagePlugin.ImageFileDirectory_v2()
    ifd[274]=rotation
    if fei:
        ifd[34682]=f"[Scan]\r\nPixelWidth={pitch[0]}\r\nPixelHeight={pitch[1]}\r\n"
        ifd[34683]=f"<Metadata><Acquisition><AcquisitionStartDateTime>{ts}</AcquisitionStartDateTime></Acquisition><BinaryResult><Detector>{det}</Detector><DetectorIndex>{index}</DetectorIndex></BinaryResult></Metadata>"
    # Test-only writer supports signed and unsigned TIFF16.
    import tifffile
    tags=[(int(k),'s',0,v,False) for k,v in ifd.items() if k!=274]+[(274,'H',1,rotation,False)]
    arr=(plane+32768).astype(np.uint16) if mode=='biased' else plane.astype(np.int16)
    tifffile.imwrite(path,arr,photometric='minisblack',metadata=None,extratags=tags,resolution=(25400,25400))
    return path


@pytest.mark.parametrize("shape,factor,encoding",[((37,73),2,'signed'),((41,41),4,'biased')])
def test_binned_camera_needs_exact_calibrated_original_tiff(tmp_path,shape,factor,encoding):
    pytest.importorskip("h5py");pytest.importorskip("tifffile")
    import numpy as np
    from PIL import Image
    from pptx import Presentation
    p=tmp_path/'camera.emd';raw=_camera_fixture(p,shape=shape,factor=factor);t=_calibrated_tiff(tmp_path/'independent.tif',raw[:,:,0],mode=encoding)
    flags=["--source",str(t),"--source",str(p)]  # roles by type, not filename or attachment order
    before=sha256(p.read_bytes()).hexdigest();ts=sha256(t.read_bytes()).hexdigest()
    dst=tmp_path/'out';cli=[sys.executable,str(SCRIPTS/'scientific_ppt.py'),'--request',Q+'，用同一帧原厂标定 TIFF 核对像距','--brief',*flags]
    spec=json.loads(subprocess.check_output(cli))['source_binding']['parameters']
    assert spec['full_camera_readout']['declared_image_size_xy']==[shape[1]*factor,shape[0]*factor]
    assert spec['calibration_tiff']['sha256']==ts and spec['pixel_nm_xy']==pytest.approx([1,3])
    out=subprocess.run(cli+['--execute','--output',str(dst)],capture_output=True,text=True)
    assert out.returncode==0,(out.stdout,out.stderr)
    r=json.loads((dst/'measurements.json').read_text());assert r['source_sha256']==sha256(p.read_bytes()).hexdigest()==before
    assert r['calibration_tiff']['sha256']==sha256(t.read_bytes()).hexdigest()==ts
    assert r['full_camera_readout']['readout_ltrb']==[0,0,shape[1],shape[0]]
    assert r['full_camera_readout']['binning_xy']==[factor,factor] and r['field_nm_xy']==pytest.approx([shape[1],shape[0]*3])
    pic,bar,label,_=Presentation(dst/'microscopy.pptx').slides[0].shapes
    assert np.array_equal(np.asarray(Image.open(io.BytesIO(pic.image.blob)),dtype=np.int32)-32768,raw[:,:,0])
    assert label.text=='12 nm' and bar.width/pic.width*shape[1]==pytest.approx(12,abs=1e-4)
    assert pic.width/pic.height==pytest.approx(shape[1]/(shape[0]*3),rel=1e-5)
    bare=run_request(Q,sources=[p],destination=tmp_path/'bare')
    assert bare['status']=='needs_input' and not (tmp_path/'bare').exists()


def test_source_geometry_and_independent_tiff_must_both_agree(tmp_path):
    h5=pytest.importorskip("h5py");pytest.importorskip("tifffile")
    import numpy as np
    cases=[lambda b,d,m:b.update(DetectorIndex=3),lambda b,d,m:m['Detectors']['Detector-3'].update(DetectorName=b['Detector']),
           lambda b,d,m:d.update(DetectorType='Spectrometer'),lambda b,d,m:d['ReadOutArea'].update(left=1),
           lambda b,d,m:d['ReadOutArea'].update(bottom=73,right=37),lambda b,d,m:d['Binning'].update(height=3),
           lambda b,d,m:b['ImageSize'].update(width=73*2+1),lambda b,d,m:d['Binning'].update(width=True),
           lambda b,d,m:b.pop('Offset'),lambda b,d,m:b['Offset'].update(x=2*float(b['Offset']['x'])),
           lambda b,d,m:b.update(Transpose=True),lambda b,d,m:b.update(AcquisitionUnit="StemImage")]
    def refuse(i,p,t):
        dst=tmp_path/f'no-{i}'
        state=run_request(Q,sources=[p,t],destination=dst)
        assert state['status']=='needs_input' and not dst.exists(),(i,state)
    for i,fn in enumerate(cases):
        p=tmp_path/f's-{i}.emd';plane=_camera_fixture(p,fault=fn)[:,:,0]
        t=_calibrated_tiff(tmp_path/f's-{i}.tif',plane);refuse(i,p,t)
    p=tmp_path/'camera.emd';plane=_camera_fixture(p,shape=(41,41))[:,:,0]
    for i,kw in enumerate((dict(pitch=(.25e-9,.75e-9)),dict(pitch=(3e-9,1e-9)),dict(fei=False),
                           dict(ts='1970-01-01T00:00:05Z'),dict(ts='1970-01-01T00:00:01'),
                           dict(det='Falcon'),dict(index='0'),dict(rotation=6))):
        t=_calibrated_tiff(tmp_path/f'w-{i}.tif',plane,**kw);refuse('w'+str(i),p,t)
    for i,a in enumerate((plane.T,plane[::-1],plane[:,:-1],plane+1,plane*2)):
        t=_calibrated_tiff(tmp_path/f'pix-{i}.tif',a);refuse('pix'+str(i),p,t)
    t=_calibrated_tiff(tmp_path/'good.tif',plane)
    with h5.File(p,'a') as f:f['Data/Image/one/Data'].dims[0].label='x'
    refuse('axis',p,t)
    p=tmp_path/'version.emd';_camera_fixture(p,shape=(41,41))
    with h5.File(p,'a') as f:del f['Version'];f['Version']=[b'{"format":"Velox","version":999}']
    refuse('unknown-version',p,t)
    p=tmp_path/'wrong-camera.emd';_camera_fixture(p,shape=(41,41))
    with h5.File(p,'a') as f:
        rec='Operations/CameraInputOperation/source';del f[rec]
        f[rec]=[b'{"dataPath":"/Data/Image/one","cameraName":"Falcon"}']
    refuse('camera-name',p,t)


def test_adjusted_offset_cannot_make_sensor_pitch_or_swapped_axes_true(tmp_path):
    pytest.importorskip("h5py");pytest.importorskip("tifffile")
    for i,pitches in enumerate(((.25e-9,.75e-9),(3e-9,1e-9))):
        def self_consistent(b,d,md):
            b['PixelSize'].update(width=pitches[0],height=pitches[1])
            b['Offset'].update(x=-73*pitches[0]/2,y=-37*pitches[1]/2)
        p=tmp_path/f'c{i}.emd';raw=_camera_fixture(p,factor=4,fault=self_consistent)
        t=_calibrated_tiff(tmp_path/f'c{i}.tif',raw[:,:,0],pitch=(1e-9,3e-9))
        for j,sources in enumerate(([p],[p,t])):
            dst=tmp_path/f'no{i}-{j}';r=run_request(Q,sources=sources,destination=dst)
            assert r['status']=='needs_input' and not dst.exists()
