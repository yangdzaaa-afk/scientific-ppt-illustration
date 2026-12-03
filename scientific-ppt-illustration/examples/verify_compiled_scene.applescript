-- SPDX-License-Identifier: MIT
-- Move one named task-copy object and save; touch only exact task paths.
on run argv
    set mode to item 1 of argv
    set taskPath to item 2 of argv
    set savedPath to item 3 of argv
    set taskName to item 4 of argv
    set slideNumber to (item 5 of argv) as integer
    set shapeName to item 6 of argv
    if mode is not in {"read", "edit"} then error "Unknown mode"
    with timeout of 90 seconds
        tell application "Microsoft PowerPoint"
            set doc to presentation taskName
            if (full name of doc as text) is not taskPath then error "Unexpected task path"
            try
                set targetShape to shape shapeName of slide slideNumber of doc
                if mode is "edit" then
                    set left position of targetShape to (left position of targetShape) + 12
                    set top of targetShape to (top of targetShape) + 8
                end if
                set resultText to (version as text) & linefeed & ((count slides of doc) as text)
                set resultText to resultText & linefeed & ((count shapes of slide slideNumber of doc) as text)
                set resultText to resultText & linefeed & (left position of targetShape as text) & linefeed & (top of targetShape as text)
                set resultText to resultText & linefeed & (width of targetShape as text) & linefeed & (height of targetShape as text)
                if mode is "edit" then
                    save doc in (POSIX file savedPath) as save as Open XML presentation
                    set savedDoc to presentation (my baseName(savedPath))
                    if (full name of savedDoc as text) is not savedPath then error "Unexpected saved path"
                    close savedDoc saving no
                else
                    close doc saving no
                end if
                return resultText
            on error errorText number errorNumber
                my closeTask(taskName,taskPath)
                if savedPath is not "" then my closeTask(my baseName(savedPath),savedPath)
                error errorText number errorNumber
            end try
        end tell
    end timeout
end run

on baseName(filePath)
    set oldDelimiters to AppleScript's text item delimiters
    set AppleScript's text item delimiters to "/"
    set fileName to last text item of filePath
    set AppleScript's text item delimiters to oldDelimiters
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
