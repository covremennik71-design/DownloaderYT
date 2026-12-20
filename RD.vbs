Option Explicit

Dim fso, shell, baseDir, scriptPath
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
scriptPath = fso.BuildPath(baseDir, "downloader.py")

On Error Resume Next
shell.CurrentDirectory = baseDir
shell.Run "pythonw.exe """ & scriptPath & """", 0, False
If Err.Number <> 0 Then
    MsgBox "Failed to start pythonw.exe. Install Python 3 and add it to PATH." & vbCrLf & Err.Description, vbCritical, "YouTube Downloader"
End If
