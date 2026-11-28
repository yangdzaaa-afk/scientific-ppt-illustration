-- SPDX-License-Identifier: MIT
-- Copyright (c) 2026 scientific-ppt-illustration contributors
-- Open exactly one isolated task copy through PowerPoint's native document API.
-- Read-only polling verifies the opened document's identity separately.
on run argv
    set taskPath to item 1 of argv
    set taskAlias to (POSIX file taskPath) as alias
    with timeout of 30 seconds
        tell application "Microsoft PowerPoint"
            activate
            open taskAlias
        end tell
    end timeout
    -- PowerPoint's open command may have no result. Return our own value so
    -- osascript does not fail while coercing that missing command result.
    return "OPEN_SENT"
end run
