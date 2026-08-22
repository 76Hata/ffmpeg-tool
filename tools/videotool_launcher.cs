using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        string home = Path.GetDirectoryName(Application.ExecutablePath);
        string launcher = Path.Combine(home, "tools", "launcher.py");
        if (!File.Exists(launcher))
        {
            Fail("tools\\launcher.py が見つかりません。\n" + home);
            return;
        }

        string pythonw = FindPythonw(home);
        if (pythonw == null)
        {
            Fail("Python 3.10 以降が見つかりません。Python をインストールしてください。");
            return;
        }

        var psi = new ProcessStartInfo();
        psi.FileName = pythonw;
        psi.Arguments = "\"" + launcher + "\"";
        psi.WorkingDirectory = home;
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.EnvironmentVariables["VIDEOTOOL_HOME"] = home;

        try
        {
            using (Process proc = Process.Start(psi))
            {
                if (proc == null)
                {
                    Fail("VideoTool を起動できませんでした。");
                    return;
                }
                proc.WaitForExit();
            }
        }
        catch (Exception ex)
        {
            Fail(ex.Message);
        }
    }

    private static string FindPythonw(string home)
    {
        string bundled = Path.Combine(home, "runtime", "pythonw.exe");
        if (File.Exists(bundled))
        {
            return bundled;
        }

        string py = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Programs",
            "Python",
            "Launcher",
            "py.exe"
        );
        string fromPy = PythonwFromPy(py);
        if (fromPy != null)
        {
            return fromPy;
        }

        string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string part in pathEnv.Split(Path.PathSeparator))
        {
            if (part.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0)
            {
                continue;
            }
            string candidate = Path.Combine(part.Trim().Trim('"'), "pythonw.exe");
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }
        return null;
    }

    private static string PythonwFromPy(string py)
    {
        if (!File.Exists(py))
        {
            return null;
        }
        try
        {
            var psi = new ProcessStartInfo();
            psi.FileName = py;
            psi.Arguments = "-3 -c \"import sys; print(sys.executable)\"";
            psi.UseShellExecute = false;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.CreateNoWindow = true;
            using (Process p = Process.Start(psi))
            {
                if (p == null)
                {
                    return null;
                }
                string output = (p.StandardOutput.ReadToEnd() ?? "").Trim();
                p.WaitForExit(15000);
                if (p.ExitCode != 0 || output.Length == 0)
                {
                    return null;
                }
                string dir = Path.GetDirectoryName(output);
                if (dir == null)
                {
                    return null;
                }
                string pythonw = Path.Combine(dir, "pythonw.exe");
                return File.Exists(pythonw) ? pythonw : null;
            }
        }
        catch
        {
            return null;
        }
    }

    private static void Fail(string message)
    {
        MessageBox.Show(message, "VideoTool", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}
