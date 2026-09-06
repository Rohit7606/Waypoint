' Starts Waypoint with no console window.
' Double-click this, or drop a shortcut to it in your Startup folder.
Dim sh, fso, here, py
Set sh  = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here
py = "pythonw.exe"
sh.Run """" & py & """ """ & here & "\main.py""", 0, False
