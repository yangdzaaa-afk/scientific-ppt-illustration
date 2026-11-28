-- SPDX-License-Identifier: MIT
-- Copyright (c) 2026 scientific-ppt-illustration contributors
on run argv
    set taskPath to item 1 of argv
    set taskName to item 2 of argv
    with timeout of 6 seconds
        tell application "Microsoft PowerPoint"
            if not (exists presentation taskName) then return "NOTFOUND"
            try
                set actualPath to (get full name of presentation taskName) as text
            on error errorText number errorNumber
                if errorNumber is -1728 then return "NOTFOUND"
                error errorText number errorNumber
            end try
            if actualPath is taskPath then return "FOUND"
            error "A presentation with the task name has an unexpected full path."
        end tell
    end timeout
end run
