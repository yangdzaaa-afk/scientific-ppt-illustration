-- SPDX-License-Identifier: MIT
-- Copyright (c) 2026 scientific-ppt-illustration contributors
-- Only build_native_scenes.py examples are supported. No UI scripting.
-- argv: mode (read/edit/local), unique task path, new saved path (edit only), task name.
on run argv
    set probeMode to item 1 of argv
    set taskPath to item 2 of argv
    set savedPath to item 3 of argv
    set taskName to item 4 of argv
    if probeMode is not in {"read", "edit", "local"} then error "Unknown verification mode."
    with timeout of 90 seconds
        tell application "Microsoft PowerPoint"
            set taskPresentation to presentation taskName
            if (full name of taskPresentation as text) is not taskPath then error "Unexpected source path; no edits performed."
            try
                if probeMode is "read" then return my readState(taskPresentation)
                set vesselGroup to shape "Three-electrode cell" of slide 3 of taskPresentation
                if probeMode is "local" then
                    -- The Mac document API cannot address this group's children.
                    -- Ungroup only this separate disposable copy; never save it.
                    set fragments to ungroup vesselGroup
                    set electrode to shape "Three-electrode cell / Working electrode" of slide 3 of taskPresentation
                    set originalColor to fore color of fill format of electrode
                    set fore color of fill format of electrode to {40, 120, 180}
                    if (fore color of fill format of electrode) is not {40, 120, 180} then error "Internal electrode recolor did not apply."
                    set fore color of fill format of electrode to originalColor
                    close taskPresentation saving no
                    return "PASS: internal working electrode recolored after ungroup; restored color and closed disposable copy without saving."
                end if

                set groupLeft to left position of vesselGroup
                set left position of vesselGroup to groupLeft + 6
                if (left position of vesselGroup) is not (groupLeft + 6) then error "Group move did not apply."
                set left position of vesselGroup to groupLeft

                set potentiostat to shape "Potentiostat" of slide 3 of taskPresentation
                set originalColor to fore color of fill format of potentiostat
                set fore color of fill format of potentiostat to {80, 130, 150}
                if (fore color of fill format of potentiostat) is not {80, 130, 150} then error "Fill color edit did not apply."
                set fore color of fill format of potentiostat to originalColor

                set labelShape to shape "Potentiostat label" of slide 3 of taskPresentation
                set originalText to content of text range of text frame of labelShape
                set originalLabelWidth to width of labelShape
                set originalLabelHeight to height of labelShape
                set content of text range of text frame of labelShape to originalText & " test"
                if (content of text range of text frame of labelShape) is not (originalText & " test") then error "Text edit did not apply."
                set content of text range of text frame of labelShape to originalText
                set width of labelShape to originalLabelWidth
                set height of labelShape to originalLabelHeight
                if (width of labelShape) is not originalLabelWidth or (height of labelShape) is not originalLabelHeight then error "Text box geometry was not restored."

                set plate to shape "Base / machined plate" of slide 1 of taskPresentation
                set plate3d to threeD format of plate
                set originalDepth to depth of plate3d
                set originalBevelWidth to bevel top inset of plate3d
                set originalBevelDepth to bevel top depth of plate3d
                set originalRotationY to rotation Y of plate3d
                set depth of plate3d to originalDepth + 3
                set bevel top inset of plate3d to originalBevelWidth + 0.5
                set bevel top depth of plate3d to originalBevelDepth + 0.5
                set rotation Y of plate3d to originalRotationY + 5
                if (depth of plate3d) is not (originalDepth + 3) then error "Extrusion edit did not apply."
                if (bevel top inset of plate3d) is not (originalBevelWidth + 0.5) then error "Bevel width edit did not apply."
                if (bevel top depth of plate3d) is not (originalBevelDepth + 0.5) then error "Bevel height edit did not apply."
                if (rotation Y of plate3d) is not (originalRotationY + 5) then error "3-D rotation edit did not apply."
                set depth of plate3d to originalDepth
                set bevel top inset of plate3d to originalBevelWidth
                set bevel top depth of plate3d to originalBevelDepth
                set rotation Y of plate3d to originalRotationY

                save taskPresentation in (POSIX file savedPath) as save as Open XML presentation
                set savedName to my baseName(savedPath)
                set savedPresentation to presentation savedName
                if (full name of savedPresentation as text) is not savedPath then error "Saved an unexpected task copy."
                close savedPresentation saving no
                return "PASS: group move, fill recolor, native text, extrusion, bevel width/height and 3-D rotation; restored, saved and closed."
            on error errorText number errorNumber
                -- Close only a path-checked task copy. No other document is targeted.
                my closeTask(taskName, taskPath)
                if savedPath is not "" then my closeTask(my baseName(savedPath), savedPath)
                error errorText number errorNumber
            end try
        end tell
    end timeout
end run

on baseName(filePath)
    set previousDelimiters to AppleScript's text item delimiters
    set AppleScript's text item delimiters to "/"
    set fileName to last text item of filePath
    set AppleScript's text item delimiters to previousDelimiters
    return fileName
end baseName

on closeTask(taskName, taskPath)
    tell application "Microsoft PowerPoint"
        try
            set taskPresentation to presentation taskName
            if (full name of taskPresentation as text) is taskPath then close taskPresentation saving no
        end try
    end tell
end closeTask

on readState(taskPresentation)
    tell application "Microsoft PowerPoint"
        set vesselGroup to shape "Three-electrode cell" of slide 3 of taskPresentation
        set potentiostat to shape "Potentiostat" of slide 3 of taskPresentation
        set colorValues to get fore color of fill format of potentiostat
        set labelShape to shape "Potentiostat label" of slide 3 of taskPresentation
        set plate3d to threeD format of shape "Base / machined plate" of slide 1 of taskPresentation
        return "powerpoint_version" & tab & version & linefeed & ¬
            "slide_count" & tab & (count slides of taskPresentation) & linefeed & ¬
            "group_left" & tab & (left position of vesselGroup) & linefeed & ¬
            "potentiostat_rgb" & tab & (item 1 of colorValues as text) & "," & (item 2 of colorValues as text) & "," & (item 3 of colorValues as text) & linefeed & ¬
            "label_text" & tab & (content of text range of text frame of labelShape) & linefeed & ¬
            "label_width" & tab & (width of labelShape) & linefeed & ¬
            "label_height" & tab & (height of labelShape) & linefeed & ¬
            "plate_depth" & tab & (depth of plate3d) & linefeed & ¬
            "bevel_top_inset" & tab & (bevel top inset of plate3d) & linefeed & ¬
            "bevel_top_depth" & tab & (bevel top depth of plate3d) & linefeed & ¬
            "rotation_x" & tab & (rotation X of plate3d) & linefeed & ¬
            "rotation_y" & tab & (rotation Y of plate3d) & linefeed & ¬
            "rotation_z" & tab & (rotation Z of plate3d)
    end tell
end readState
