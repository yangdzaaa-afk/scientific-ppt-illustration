# Native Origin peer style return to a saved PPTX

Windows, Python 3.13.17, baseline 8db7961e106be0b4b699e81449d7d6ef090ec96f.
Three synthetic single-layer Origin graphs. Each contains 101 rows of shared
time and four response columns, two native groups of two lines, four linked
legend entries. No manuscript input. Existing Origin process left alone.

The unified request was “参照 base.pptx 中的“1/left”和“1/right”同组单层线图的实际绘图区、字号和线宽调整“1/target”，只将该 Origin 图写回新 PPT 副本。”
One --source base.pptx, --execute --allow-host --output final.pptx.
The pre-existing OPJU-only route stopped at the project. The new opt-in path
uses the embedded target itself, the existing peer measurement and private
Origin copy / PowerPoint paste path, and origin_package.replace. No AddOLEObject.

First trial hit WinError 32 when the nested private session retained styled.opju.
Resetting that private project before temporary cleanup released the lock.
Width-based conversion also yielded 62.52539 mm vs a 62.51986 mm slot.
The new placement fits inside the original rectangle without stretching.
The original effective frame and point checks still apply.

| Effective measurement | Peer goal | Returned |
|---|---:|---:|
| Plot width mm |55.65493|55.63895|
| Plot height mm |44.88698|44.87409|
| Tick pt |6.60059|6.59869|
| Title pt |7.20064|7.19857|
| Axis pt |0.60005|0.59988|
| Line pt |0.90008|0.89982|

Private PowerPoint opened the candidate, exported PNG, saved another PPTX,
closed and reopened it. All three remained type 7 Origin95.Graph with the
same OLE, Contents, EMF and geometry after that round trip. Re-export identical.
Only slide1.xml, oleObject1.bin and image1.emf differed from the source.
20,414 changed pixels, none outside [57,71,714,532) on the 2200 px export.
The other two object records remained identical.

SHA256 evidence

- Source 76a63ed533b08a98fc62060bcd938c4cd04d5056dcc0db678e8bdb050902b40c
- Candidate 59d8fede9ac214531af62e7ebc93c76c92ae0f35699b450b6a3406249282830b
- Exclusive canonical slide XML excluding target in both files d4f8c2d725d3c6150d5dfbf05ba714f3462e1683e3c3835da00bd84910b4c74c
- Reopened embedded project b1889ceac30ed2be77adbcb1e7d23578d5d61afff107e76c887dfaa051c563a4
- Source and returned Origin data / grouping fingerprint 89ecb744927d054bf69b8beeb302305241808c2c69fe3f17fb4c187a4df8743e

Independent private Origin reopened the extracted project and compared all
505 values to the source OPJU. Widths 3,3,3,3 became 3,5,3,3 after editing
the second plot and reopening a separate test project. Changing only the second
native group palette to #1A6FE1 and #438E67 updated the linked legend.
First group remained #515151 and #F14040. Confirmed by reading the group
increment vectors after save/reopen. Ordinary plot colour alone returned the
same base colour for all members. Group flags 1,2,1,2 and all data persisted.
No direct double-click activation or live in-place writeback was attempted
with an existing Origin process. Those flags remain not tested.

For a separate synthetic Word handoff, named a copy of the candidate slide
Figure 1, rechecked all OLE records and reviewed the export and paired ROI.
The approved candidate changed only image1.png and core properties. Private
Word reopened both files with one page, identical text and a 432 × 120.15 pt
image, left/top crop zero. No SI or manuscript content was involved.

38 targeted tests passed including unsupported requests, wrong pin, unknown
target, duplicate references, missing worksheet and unreadable group colour.
The prior opt-in new-deck single-group host test was excluded.
