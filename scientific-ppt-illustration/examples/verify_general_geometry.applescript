-- SPDX-License-Identifier: MIT
-- Native movement and attachment checks for build_general_geometry_benchmark.
on run argv
    set mode to item 1 of argv
    set taskPath to item 2 of argv
    set savedPath to item 3 of argv
    set taskName to item 4 of argv
    if mode is not in {"read", "edit"} then error "Unknown verification mode."
    with timeout of 90 seconds
        tell application "Microsoft PowerPoint"
            set doc to presentation taskName
            if (full name of doc as text) is not taskPath then error "Unexpected task path."
            try
                if mode is "read" then
                    set state to my readState(doc)
                    close doc saving no
                    return state
                end if
                set targetShape to shape "Target" of slide 6 of doc
                set targetCaption to shape "Target caption" of slide 6 of doc
                set originalLeft to left position of targetShape
                set originalTop to top of targetShape
                set left position of targetShape to originalLeft + 24
                set top of targetShape to originalTop + 30
                set left position of targetCaption to (left position of targetCaption) + 24
                set top of targetCaption to (top of targetCaption) + 30
                -- Do not issue RerouteConnections: this probe checks automatic
                -- endpoint following caused by the native shape move itself.
                set state to my readState(doc)
                save doc in (POSIX file savedPath) as save as Open XML presentation
                set savedName to my baseName(savedPath)
                set savedDoc to presentation savedName
                if (full name of savedDoc as text) is not savedPath then error "Unexpected saved path."
                close savedDoc saving no
                return state
            on error errorText number errorNumber
                my closeTask(taskName,taskPath)
                if savedPath is not "" then my closeTask(my baseName(savedPath),savedPath)
                error errorText number errorNumber
            end try
        end tell
    end timeout
end run

on readState(doc)
    tell application "Microsoft PowerPoint"
        set targetShape to shape "Target" of slide 6 of doc
        set edge to shape "Dynamic transfer" of slide 6 of doc
        set resultText to (version as text) & linefeed & ((count slides of doc) as text)
        set resultText to resultText & linefeed & (left position of targetShape as text) & linefeed & (top of targetShape as text)
        set resultText to resultText & linefeed & (left position of edge as text) & linefeed & (top of edge as text)
        set resultText to resultText & linefeed & (width of edge as text) & linefeed & (height of edge as text)
        return resultText
    end tell
end readState

on baseName(filePath)
    set previousDelimiters to AppleScript's text item delimiters
    set AppleScript's text item delimiters to "/"
    set fileName to last text item of filePath
    set AppleScript's text item delimiters to previousDelimiters
    return fileName
end baseName

on closeTask(taskName,taskPath)
    tell application "Microsoft PowerPoint"
        try
            set doc to presentation taskName
            if (full name of doc as text) is taskPath then close doc saving no
        end try
    end tell
end closeTask
