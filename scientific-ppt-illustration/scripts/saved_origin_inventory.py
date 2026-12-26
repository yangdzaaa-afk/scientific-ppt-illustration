# SPDX-License-Identifier: MIT
"""Recognize a read-only request for all Native Origin project pages/layers; never run the host."""
import re

BOUNDARY = ("Requires permission to open a disposable copy in licensed Windows Origin (--allow-host). "
            "Discovery does not observe layer contents, plot groups, worksheet links or legend values. No project or PPT is changed.")
def requested(text):
    s=re.sub(r"\s+","",text.strip().rstrip("。.!！")).casefold()
    if len(s)>410 or re.search(r"ppt|powerpoint|word|\.docx|\.png|\.jpe?g",s):return None
    op=r"(?:请)?(?:帮我)?(?:先)?(?:只读|仅|只)?(?:清点|盘点|列出|查看|检查)"
    source=r"(?:这份|这个|该|已有的?|当前的?|所附的?|附件中的?)?(?:origin(?:pro)?(?:工程|项目|图稿|图|文件)|opju?)(?:文件)?(?:中|里)?的?"
    target=r"(?:图层|图页|图例|工作表|数据列|数据集|曲线组|曲线分组|绘图组|数据来源|曲线数据来源|数据表|工作簿|数据列绑定)"
    targets=r"(?:所有|全部)?"+target+r"(?:(?:和|与|及|、|以及|,|，)"+target+r")*"
    tail=r"(?:[,，;；](?:先)?(?:不要|不|别|无需|不用)(?:修改|改动|改)(?:原稿|原工程|文件)?|[,，;；]保持原稿不变)?"
    if re.fullmatch(op+source+targets+tail,s):return True
    if (re.match(op,s) and re.search(r"origin(?:pro)?(?:工程|项目|图稿|图)|opju?",s)
            and re.search(target,s) and not re.search(r"然后|并且|另行",s)):
        return False
    return None
