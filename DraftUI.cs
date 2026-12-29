using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Automation;

// This helper can only inspect a caller-pinned editor. No paths, input or commands.
class DraftUI {
    [DllImport("user32.dll")] static extern bool IsChild(IntPtr parent,IntPtr child);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern IntPtr GetLastActivePopup(IntPtr parent);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder name,int count);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out int pid);
    static void Require(bool value) { if(!value) throw new InvalidOperationException(); }
    static string Class(IntPtr h) {
        var name=new StringBuilder(128);
        Require(GetClassName(h,name,128)>0);
        return name.ToString().ToLowerInvariant();
    }
    static void Check(IntPtr root,IntPtr child,int pid) {
        int a=0,b=0;
        Require(root!=IntPtr.Zero && child!=IntPtr.Zero && IsChild(root,child));
        Require(GetWindowThreadProcessId(root,out a)!=0 && GetWindowThreadProcessId(child,out b)!=0);
        Require(pid==a && pid==b && pid>0);
        string cls=Class(child);
        Require(cls=="edit" || cls=="richeditd2dpt" || cls=="richedit50w");
    }
    internal static string Read(IntPtr root, IntPtr child, int pid, bool live) {
        Check(root,child,pid);
        if(live) Require(Class(root)=="notepad" && GetForegroundWindow()==root && GetLastActivePopup(root)==root);
        var node=AutomationElement.FromHandle(child);
        var state=node.Current;
        Require(state.ProcessId==pid && state.NativeWindowHandle==child.ToInt32() && state.IsEnabled &&
                !state.IsPassword && (state.ControlType==ControlType.Edit || state.ControlType==ControlType.Document));
        if(live) Require(state.HasKeyboardFocus && !state.IsOffscreen);
        object pattern;
        string text;
        if(node.TryGetCurrentPattern(ValuePattern.Pattern,out pattern)) {
            var value=((ValuePattern)pattern).Current;
            Require(!value.IsReadOnly);
            text=value.Value;
        } else {
            Require(node.TryGetCurrentPattern(TextPattern.Pattern,out pattern));
            text=((TextPattern)pattern).DocumentRange.GetText(1400);
        }
        Check(root,child,pid);
        if(live) Require(GetForegroundWindow()==root && GetLastActivePopup(root)==root && node.Current.HasKeyboardFocus);
        Require(text.Length<=1399);
        return text.Replace("\r\n","\n").Replace("\r","\n");
    }
    [MTAThread]
    static int Main(string[] args) {
        try {
            Require(args.Length==3);
            var root=new IntPtr(long.Parse(args[0]));
            var child=new IntPtr(long.Parse(args[1]));
            int pid=int.Parse(args[2]);
            string result=Read(root,child,pid,true);
            Console.WriteLine("READ "+Convert.ToBase64String(Encoding.UTF8.GetBytes(result)));
            return 0;
        } catch { return 1; }
    }
}
