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
            // Python comes inside the archive; nobody has to install it. Missing files almost always mean imurd.exe was
            // opened inside the zip: Explorer then extracts only this file to a temporary folder.
            if (InsideArchive(root))
                return Fail(Russian ? "Программа запущена прямо из архива, так она не работает. Закройте это окно, нажмите на архив правой кнопкой, выберите «Извлечь всё…» и запустите imurd.exe из распакованной папки. Устанавливать Python не нужно: он уже в архиве."
                    : "The program was started from inside the archive, which does not work. Close this window, right-click the archive, choose \"Extract All…\" and run imurd.exe from the extracted folder. There is no need to install Python: it comes in the archive.");
            return Fail(Russian ? "Папка программы неполная: рядом с imurd.exe нет папки python или файла manager.py. Распакуйте архив заново целиком (правая кнопка → «Извлечь всё…»). Устанавливать Python не нужно: он уже в архиве."
                : "The program folder is incomplete: the python folder or manager.py is missing next to imurd.exe. Extract the whole archive again (right-click, \"Extract All…\"). There is no need to install Python: it comes in the archive.");
        }
        var start = new ProcessStartInfo(python)
        {
            Arguments = Quote(script) + (args.Length > 0 ? " " + string.Join(" ", Array.ConvertAll(args, Quote)) : ""),
            WorkingDirectory = root,
            UseShellExecute = false,
        };
        // The folder the person started imurd in: a project folder opens without asking (as with claude in a terminal).
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("IMURD_CWD")))
            start.EnvironmentVariables["IMURD_CWD"] = Environment.CurrentDirectory;
        // Ctrl+C reaches the program through the shared console; the launcher only waits for it.
        Console.CancelKeyPress += (sender, e) => { e.Cancel = true; };
        try
        {
            using (var process = Process.Start(start))
            {
                process.WaitForExit();
                if (process.ExitCode != 0) return Fail(Russian ? "Программа завершилась с ошибкой (код " + process.ExitCode + "). Текст ошибки выше."
                    : "The program ended with an error (code " + process.ExitCode + "). The error text is above.");
                return 0;
            }
        }
        catch (Exception e)
        {
            return Fail((Russian ? "Не удалось запустить Python: " : "Could not start Python: ") + e.Message);
        }
    }

    // Explorer opens a zip in place and extracts a started file to %TEMP%\Temp1_<name>.zip\; 7-Zip and WinRAR use
    // %TEMP%\7z* and %TEMP%\Rar$*.
    static bool InsideArchive(string root)
    {
        string temp = Path.GetFullPath(Path.GetTempPath()).TrimEnd('\\') + "\\";
        if (!root.StartsWith(temp, StringComparison.OrdinalIgnoreCase)) return false;
        string rest = root.Substring(temp.Length);
        return rest.StartsWith("Temp", StringComparison.OrdinalIgnoreCase) || rest.StartsWith("7z", StringComparison.OrdinalIgnoreCase)
            || rest.StartsWith("Rar$", StringComparison.OrdinalIgnoreCase) || rest.IndexOf(".zip", StringComparison.OrdinalIgnoreCase) >= 0;
    }

    static bool Russian
    {
        get { return System.Globalization.CultureInfo.InstalledUICulture.TwoLetterISOLanguageName == "ru" || System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "ru"; }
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
        Console.WriteLine(Russian ? "Нажмите Enter, чтобы закрыть окно." : "Press Enter to close the window.");
        try { Console.ReadLine(); } catch (IOException) { }
        return 1;
    }
}
