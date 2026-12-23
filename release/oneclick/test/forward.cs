// forward.cs - test helper only (guards.ps1 compiles it): a small .exe that stands in for adb.exe or python.exe in the
// launcher test. SPDX-License-Identifier: AGPL-3.0-or-later
// Next to the .exe lies <name>.exe.target: line 1 = the program to run, line 2 (optional) = a shell script.
// With a script, the arguments are handed over in a NUL-separated file (--argfile), so no quoting can change them.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;

public static class Forward
{
    public static int Main(string[] args)
    {
        string[] target = File.ReadAllLines(Assembly.GetExecutingAssembly().Location + ".target");
        string argFile = null;
        StringBuilder line = new StringBuilder();
        if (target.Length > 1 && target[1].Length > 0)
        {
            if (args.Length == 1 && args[0] == "version") { Console.WriteLine("Android Debug Bridge version 1.0.41 (stub)"); return 0; }
            StringBuilder all = new StringBuilder();
            foreach (string a in args) { all.Append(a); all.Append('\0'); }
            argFile = Path.GetTempFileName();
            File.WriteAllText(argFile, all.ToString(), new UTF8Encoding(false));
            line.Append('"').Append(target[1]).Append("\" --argfile \"").Append(argFile.Replace('\\', '/')).Append('"');
        }
        else
        {
            foreach (string a in args) { line.Append('"').Append(a).Append("\" "); }
        }
        ProcessStartInfo info = new ProcessStartInfo(target[0], line.ToString());
        info.UseShellExecute = false;
        Process p = Process.Start(info);
        p.WaitForExit();
        if (argFile != null) { File.Delete(argFile); }
        return p.ExitCode;
    }
}