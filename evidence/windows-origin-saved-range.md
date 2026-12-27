# Windows OriginPro 10.4.0 saved-range retest

Base e083905af35ac7e1aa93ce73aa533c8c419f860e. Windows 11, Python 3.13.17.
Run the test_saved_lens_xrange.py module with SPI_TEST_PRIVATE_ORIGIN=1 using
the private host guard. 49 passed, including the two previously failing cases.
No other Windows acceptance nodes were rerun.

Synthetic 31-row scan with two Y columns, request 8978–8987 eV.
Center/diameter setters yielded 8978.002165087957–8986.999381403442.
Even assigning the original x1 to itself refreshed the stale page rectangle.
In a no-edit save/reopen control the lower edge moved from 0.20003890991210938
to 0.20006070658564568 while native top, height, center and span did not change.
The move event also copied the serialized Y edges onto the detail axis.

New builds use scale endpoints with both implicit and explicit linear axes.
The X tolerance remains 9e-7 eV for this interval. Both cases reopened at
8978–8987 with the original detail Y limits exactly 0.2–0.5. The live ring Y
edges must not change. After serialization on ordinary linear Y, require both
identical native vertical geometry after refresh and less than half a logical
drawing unit of edge drift. Return the offsets in the report. Do not interpret
this as bitwise preservation of the serialized edge doubles.

The previously saved endpoint sample also passed on a copy. The original
center/diameter event cannot represent this interval accurately and still
refuses publication. No migration of existing scripts. The native event
checks do not exercise the mouse or PowerPoint OLE activation.
