-- SPDX-License-Identifier: MIT
-- Copyright (c) 2026 scientific-ppt-illustration contributors
-- Read back PowerPoint-native 3D properties from an identity-checked task copy.
on run argv
    set taskPath to item 1 of argv
    set taskName to item 2 of argv
    with timeout of 60 seconds
        tell application "Microsoft PowerPoint"
            set doc to presentation taskName
            if (full name of doc as text) is not taskPath then error "Unexpected task path"
            set fov3d to threeD format of shape "FOV 45 plate" of slide 13 of doc
            set contour3d to threeD format of shape "Contour 1" of slide 15 of doc
            set material3d to threeD format of shape "clear bead" of slide 4 of doc
            set fovValue to field of view of fov3d
            set contourValue to contour width of contour3d
            set materialValue to preset material of material3d
            set bottomValue to bevel bottom depth of contour3d
            set resultText to "powerpoint_version" & tab & version & linefeed & ¬
                "slide_count" & tab & (count slides of doc) & linefeed & ¬
                "fov" & tab & fovValue & linefeed & ¬
                "contour_width" & tab & contourValue & linefeed & ¬
                "material" & tab & materialValue & linefeed & ¬
                "bevel_bottom_depth" & tab & bottomValue
            close doc saving no
            return resultText
        end tell
    end timeout
end run
