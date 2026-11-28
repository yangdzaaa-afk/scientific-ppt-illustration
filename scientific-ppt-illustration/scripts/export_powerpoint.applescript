-- SPDX-License-Identifier: MIT
-- Copyright (c) 2026 scientific-ppt-illustration contributors
-- Use PowerPoint's document API, never UI scripting or the active presentation.
on run argv
    set taskPath to item 1 of argv
    set pdfPath to item 2 of argv
    set roundtripPath to item 3 of argv
    set taskName to item 4 of argv
    with timeout of 180 seconds
        tell application "Microsoft PowerPoint"
            set taskDocument to presentation taskName
            if (full name of taskDocument as text) is not taskPath then error "PowerPoint opened an unexpected document; no save or close performed."
            set pageCount to count slides of taskDocument
            set appVersion to version
            save taskDocument in (POSIX file pdfPath) as save as PDF
            if roundtripPath is not "" then
                save taskDocument in (POSIX file roundtripPath) as save as Open XML presentation
                -- Save As changes the presentation name. Reacquire by its new
                -- name and verify its path before closing this task document.
                set AppleScript's text item delimiters to "/"
                set savedName to last text item of roundtripPath
                set AppleScript's text item delimiters to ""
                set taskDocument to presentation savedName
                if (full name of taskDocument as text) is not roundtripPath then error "PowerPoint saved an unexpected document; no close performed."
            end if
            close taskDocument saving no
            return (pageCount as text) & linefeed & appVersion
        end tell
    end timeout
end run
