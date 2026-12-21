// imurd.exe: starts the program with the Python next to it, in this console. A file Windows can sign and show
// with a name and version, unlike start.bat. Built by tools/build_portable.ps1 with csc.exe of .NET Framework 4,
// which every Windows 10 and 11 has.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;

[assembly: AssemblyTitle("imurd AI")]
[assembly: AssemblyProduct("imurd AI")]
[assembly: AssemblyDescription("imurd AI: local models and a coding agent")]
[assembly: AssemblyCompany("Anatoli Drumi")]
[assembly: AssemblyCopyright("Anatoli Drumi")]
[assembly: AssemblyVersion(Imurd.Version)]
[assembly: AssemblyFileVersion(Imurd.Version)]
[assembly: AssemblyInformationalVersion(Imurd.Label)]

static class Imurd
{
    // Replaced by the build script.
    public const string Version = "0.0.0.0";
    public const string Label = "dev";

    static int Main(string[] args)
    {
        Console.OutputEncoding = System.Text.Encoding.UTF8;
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, "python", "python.exe");
        string script = Path.Combine(root, "manager.py");
        if (args.Length > 0 && args[0] == "--version")
        {
            Console.WriteLine("imurd AI " + Label);
            return 0;
        }
        if (!File.Exists(python) || !File.Exists(script))
        {
            return Fail("Не найдены python\\python.exe или manager.py рядом с imurd.exe. Распакуйте архив целиком и запускайте imurd.exe из его папки.");
        }
        var start = new ProcessStartInfo(python)
        {
            Arguments = Quote(script) + (args.Length > 0 ? " " + string.Join(" ", Array.ConvertAll(args, Quote)) : ""),
            WorkingDirectory = root,
            UseShellExecute = false,
        };
        // Ctrl+C reaches the program through the shared console; the launcher only waits for it.
        Console.CancelKeyPress += (sender, e) => { e.Cancel = true; };
        try
        {
            using (var process = Process.Start(start))
            {
                process.WaitForExit();
                if (process.ExitCode != 0) return Fail("Программа завершилась с ошибкой (код " + process.ExitCode + "). Текст ошибки выше.");
                return 0;
            }
        }
        catch (Exception e)
        {
            return Fail("Не удалось запустить Python: " + e.Message);
        }
    }

    static string Quote(string s)
    {
        if (s.Length > 0 && s.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return s;
        return "\"" + s.Replace("\\\"", "\\\\\"").Replace("\"", "\\\"") + "\"";
    }

    static int Fail(string message)
    {
        Console.WriteLine();
        Console.WriteLine(message);
        Console.WriteLine("Нажмите Enter, чтобы закрыть окно.");
        try { Console.ReadLine(); } catch (IOException) { }
        return 1;
    }
}
