using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

class Installer {
    [STAThread]
    static int Main(string[] args) {
        bool quiet = args.Length == 1 && args[0] == "--install-only";
        try {
            string app = Path.Combine(Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData), "Programs", "Stark-0.2");
            string shortcut = Path.Combine(Environment.GetFolderPath(
                Environment.SpecialFolder.Programs), "Stark 0.2 (simulation).lnk");
            if (Directory.Exists(app) || File.Exists(shortcut))
                throw new IOException("This version is already installed. Existing files preserved.");
            if (!quiet && MessageBox.Show("Install Stark for this user in " + app +
                " and create a Start menu shortcut? The shortcut runs in simulation only.",
                "Stark setup", MessageBoxButtons.OKCancel) != DialogResult.OK) return 0;
            using (var source = Assembly.GetExecutingAssembly().GetManifestResourceStream("package"))
            using (var zip = new ZipArchive(source,ZipArchiveMode.Read)) {
                zip.ExtractToDirectory(app);
            }
            string exe = Path.Combine(app,"Stark.exe");
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic link = shell.CreateShortcut(shortcut);
            link.TargetPath = exe;
            link.Arguments = "--simulate-only";
            link.WorkingDirectory = app;
            link.Save();
            if (!quiet) Process.Start(exe, "--simulate-only");
            return 0;
        } catch (Exception error) {
            if (!quiet) MessageBox.Show(error.Message, "Stark setup");
            return 1;
        }
    }
}
