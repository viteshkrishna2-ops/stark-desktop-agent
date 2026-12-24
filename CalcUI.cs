using System;
using System.IO;
using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Runtime.InteropServices;
using System.Windows.Automation;

class CalcUI {
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern IntPtr GetLastActivePopup(IntPtr hwnd);

    static readonly string[] buttons = {"num0Button","num1Button","num2Button","num3Button",
        "num4Button","num5Button","num6Button","num7Button","num8Button","num9Button",
        "plusButton","minusButton","multiplyButton","equalButton"};
    static IntPtr hwnd;
    static int owner,calc;
    static string stage = "arguments";
    static void Require(bool ok) { if(!ok) throw new InvalidOperationException(); }
    static string Identity() {
        stage="foreground";
        int pid;
        Require(hwnd!=IntPtr.Zero && GetForegroundWindow()==hwnd && IsWindowEnabled(hwnd)
            && !IsIconic(hwnd) && GetLastActivePopup(hwnd)==hwnd);
        stage="owner";
        GetWindowThreadProcessId(hwnd,out pid);
        Require(pid==owner);
        stage="process";
        using(Process host=Process.GetProcessById(owner))
        using(Process app=Process.GetProcessById(calc)) {
            if(owner!=calc) Require(String.Equals(host.MainModule.FileName,
                Path.Combine(Environment.SystemDirectory,"ApplicationFrameHost.exe"),StringComparison.OrdinalIgnoreCase));
            string dir=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"WindowsApps");
            Require(Regex.IsMatch(app.MainModule.FileName,"^"+Regex.Escape(dir)+
                @"\\Microsoft\.WindowsCalculator_[A-Za-z0-9._]+__8wekyb3d8bbwe\\CalculatorApp\.exe$",RegexOptions.IgnoreCase));
            return host.StartTime.Ticks+"-"+app.StartTime.Ticks;
        }
    }
    static AutomationElement Find(AutomationElement root,string id) {
        stage="control-"+id;
        AutomationElementCollection found=root.FindAll(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.AutomationIdProperty,id));
        Require(found.Count==1);
        AutomationElement e=found[0];
        Require(e.Current.ProcessId==calc);
        return e;
    }
    static string Normalize(string display,string expression) {
        stage="display-format";
        string d=Regex.Replace(display,@"^Display is\s+","").Replace("\u2212","-").Trim();
        Require(Regex.IsMatch(d,@"^-?(?:[0-9]{1,6}|[0-9]{1,3},[0-9]{3})$"));
        d=d.Replace(",","");
        stage="expression-format";
        string e=Regex.Replace(expression,@"^Expression is\s*","").Replace("\u00d7","*")
            .Replace("\u2212","-").Replace("plus","+").Replace("minus","-")
            .Replace("multiply by","*").Replace("times","*").Replace("equals","=").Replace(" ","");
        Require(e=="" || Regex.IsMatch(e,@"^[1-9][0-9]{0,2}[+*-](?:[1-9][0-9]{0,2}=)?$"));
        string phase=e=="" ? (d=="0"?"start":"entry") :
            e.EndsWith("=")?"result":e.Substring(0,e.Length-1)==d?"operator":"entry";
        return d+"|"+e+"|"+phase;
    }
    static string Read(string requested,out InvokePattern action) {
        action=null;
        string generation=Identity();
        stage="automation-root";
        AutomationElement root=AutomationElement.FromHandle(hwnd);
        Require(root.Current.ProcessId==owner || root.Current.ProcessId==calc);
        stage="modal";
        Require(root.FindFirst(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Window))==null);
        AutomationElement mode=Find(root,"Header");
        stage="mode";
        Require(mode.Current.Name=="Standard" || mode.Current.Name=="Standard Calculator");
        foreach(string id in buttons) {
            AutomationElement b=Find(root,id);
            stage="button-"+id;
            Require(b.Current.ControlType==ControlType.Button && b.Current.IsEnabled && !b.Current.IsOffscreen);
            object pattern;
            Require(b.TryGetCurrentPattern(InvokePattern.Pattern,out pattern));
            if(id==requested) action=(InvokePattern)pattern;
        }
        AutomationElement result=Find(root,"CalculatorResults");
        string state=Normalize(result.Current.Name,Find(root,"CalculatorExpression").Current.Name);
        string second=Identity();
        stage="changed-identity";
        Require(second==generation);
        stage="runtime-id";
        return generation+"-"+String.Join(".",result.GetRuntimeId())+"|"+state;
    }
    static bool Match(string current,string expected,string button) {
        return current==expected && Array.IndexOf(buttons,button)>=0;
    }
    [MTAThread]
    static int Main(string[] args) {
        try {
            if(args.Length==1 && args[0]=="test") {
                Require(Normalize("Display is 153","Expression is 17 times 9 equals")=="153|17*9=|result");
                Require(Normalize("Display is 0","")=="0||start");
                Require(!Match("old","new","equalButton") && !Match("a","a","clearButton"));
                Console.WriteLine("Normalization, stale generation and control checks passed.");
                return 0;
            }
            Require(args.Length==3 || args.Length==5);
            hwnd=new IntPtr(long.Parse(args[0]));
            owner=int.Parse(args[1]); calc=int.Parse(args[2]);
            InvokePattern action;
            if(args.Length==3) Console.WriteLine(Read("",out action));
            else {
                string current=Read(args[3],out action);
                stage="stale-control";
                Require(action!=null && Match(current,args[4],args[3]));
                stage="before-invoke";
                Require(GetForegroundWindow()==hwnd && IsWindowEnabled(hwnd) && GetLastActivePopup(hwnd)==hwnd);
                stage="invoke";
                action.Invoke();
                Console.WriteLine("sent");
            }
            return 0;
        } catch(Exception) { Console.Error.WriteLine("STARK_CALC:"+stage); return 1; }
    }
}
