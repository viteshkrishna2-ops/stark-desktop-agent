using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Storage.Streams;

// One process per reviewed task. The parent can interrupt a stalled provider
// without blocking the UI. The input stamp is checked again before each action.
partial class ControlUI {
    #pragma warning disable 0649 // JSON fields are assigned by JavaScriptSerializer.
    public class Target {
        public long hwnd, birth;
        public int pid;
        public string image, title;
        public IntPtr Handle { get { return new IntPtr(hwnd); } }
    }
    public class Step {
        public int target;
        public string verb,label,value,tab,branch;
        internal ControlType role;
        internal string pinned;
        internal string visualIdentity;
    }
    public class TaskSpec { public Target[] windows; public Step[] steps; public long owner; public uint stamp; }
    #pragma warning restore 0649
    class Pause : Exception { public Pause(string message):base(message) {} }

    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool GetLastInputInfo(uint[] info);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr hwnd);
    [DllImport("user32.dll")] static extern IntPtr GetLastActivePopup(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr hwnd,out int pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder text,int n);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr hwnd,IntPtr dc,uint flags);
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr hwnd,out RECT rc);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd,out RECT rc);
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr hwnd,ref POINT origin);
    [DllImport("user32.dll")] static extern bool PhysicalToLogicalPointForPerMonitorDPI(IntPtr hwnd,ref POINT point);
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int x,y; }
    [DllImport("user32.dll")] static extern bool IsChild(IntPtr parent,IntPtr child);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr hwnd,uint flags);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd,StringBuilder name,int size);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]
    static extern IntPtr SendMessageTimeout(IntPtr hwnd,uint message,IntPtr key,IntPtr flags,
        uint options,uint timeout,out IntPtr result);
    [StructLayout(LayoutKind.Sequential)] struct RECT { public int left,top,right,bottom; }
    static TaskSpec task;
    static Stopwatch watch=Stopwatch.StartNew();
    static IntPtr active;
    static void Require(bool ok,string reason) { if(!ok) throw new Pause(reason); }
    static void CheckInput() {
        uint[] input={8,0};
        Require(watch.ElapsedMilliseconds<90000,"Task timed out.");
        Require(GetLastInputInfo(input) && input[1]==task.stamp,"User took over.");
    }
    // A native UIA pattern can briefly foreground its child button. Require a
    // real parent chain and the same process. An owned popup has a different root.
    static bool Within(IntPtr window,IntPtr actual) {
        if(window==IntPtr.Zero || actual==IntPtr.Zero) return false;
        if(window==actual) return true;
        int parentPid, childPid;
        return IsChild(window,actual) && GetAncestor(actual,2)==window &&
            GetWindowThreadProcessId(window,out parentPid)!=0 &&
            GetWindowThreadProcessId(actual,out childPid)!=0 && parentPid==childPid;
    }
    static void Guard() {
        CheckInput();
        Require(Within(active,GetForegroundWindow()),"Focus changed.");
    }
    static void Identity(Target t) {
        int pid;
        var name=new StringBuilder(512);
        Require(GetWindowThreadProcessId(t.Handle,out pid)!=0 && pid==t.pid &&
            GetWindowText(t.Handle,name,512)>0 && name.ToString()==t.title &&
            !IsIconic(t.Handle) && IsWindowEnabled(t.Handle) && IsWindowVisible(t.Handle) &&
            GetLastActivePopup(t.Handle)==t.Handle,"Window changed, minimized or blocked.");
        using(var process=Process.GetProcessById(pid))
            Require(process.StartTime.ToUniversalTime().ToFileTimeUtc()==t.birth,"App process changed.");
    }
    static void Switch(Target t) {
        Guard(); Identity(t); Guard();
        if(active!=t.Handle) {
            Require(SetForegroundWindow(t.Handle),"Windows denied the approved focus change.");
            // Windows can acknowledge a foreground handoff before it finishes.
            // Wait only for this transition, without retrying or chasing focus.
            long until=watch.ElapsedMilliseconds+600;
            for(;;) {
                CheckInput();
                var actual=GetForegroundWindow();
                if(Within(t.Handle,actual)) break;
                Require((Within(active,actual) || actual==IntPtr.Zero) && watch.ElapsedMilliseconds<until,
                        "Approved window did not receive focus.");
                Thread.Sleep(12);
            }
            active=t.Handle;
        }
        Guard(); Identity(t);
    }
    static string Label(string s) { return (s??"").Trim().TrimEnd(':').Replace("&","").Trim(); }
    static bool Matches(string s,string label) {
        return String.Equals(Label(s),Label(label),StringComparison.OrdinalIgnoreCase);
    }
    static bool Supports(ControlType type,Step s) {
        switch(s.verb) {
            case "check": case "uncheck":return type==ControlType.CheckBox;
            case "expand": case "collapse":return type==ControlType.TreeItem;
            case "select":return type==ControlType.TabItem || type==ControlType.TreeItem ||
                type==ControlType.ListItem || type==ControlType.RadioButton;
            case "click":return type==ControlType.Button;
            case "type":case "fill":return type==ControlType.Edit;
            case "tab":return type==ControlType.TabItem;
            case "focus":return type==ControlType.Edit || type==ControlType.List || type==ControlType.Tree ||
                (type==ControlType.Document && s.role==type && s.pinned!=null && SearchField(s.label));
            case "verify":return type!=ControlType.Edit && type!=ControlType.Document;
            default:return false;
        }
    }
    static Step Container(Step s) {
        if(!String.IsNullOrEmpty(s.tab)) return new Step {verb="tab",label=s.tab};
        if(!String.IsNullOrEmpty(s.branch)) return new Step {verb="expand",label=s.branch};
        return null;
    }
    // Search only the approved window's accessibility tree. No text buffers,
    // private values, screenshots or control inventories are returned to Python.
    static AutomationElement Find(Target t,Step s,Step goal=null) {
        Guard(); Identity(t);
        var root=AutomationElement.FromHandle(t.Handle);
        Require(root.Current.ProcessId==t.pid,"Unexpected automation root.");
        var container=Container(s);
        if(container!=null) {
            var parent=Find(t,container);
            Require(parent!=null && Done(parent,container),"Approved tab or branch changed.");
            if(container.verb=="expand") root=parent;
        }
        var all=root.FindAll(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.IsOffscreenProperty,false));
        Guard();
        Require(all.Count<=1200,"Too many visible controls.");
        AutomationElement found=null;
        AutomationElement unnamed=null;
        // Only a terminal, read-only check in the same window may follow.
        bool terminal=task.steps.Length==1 || (task.steps.Length==2 &&
            task.steps[1].verb=="verify" && task.steps[1].target==s.target);
        bool corroborate=terminal && task.steps[0]==s && container==null &&
            (s.verb=="check" || s.verb=="uncheck") && DisplayOption(s.label);
        foreach(AutomationElement e in all) {
            Guard();
            var info=e.Current;
            Require(!info.IsPassword,"Password control present. Use manual review.");
            if(corroborate && info.ControlType==ControlType.CheckBox && info.ProcessId==t.pid &&
               String.IsNullOrWhiteSpace(info.Name) && String.Equals(info.HelpText,s.label,StringComparison.OrdinalIgnoreCase)) {
                Require(unnamed==null,"Several unnamed checkboxes match. Review manually.");
                unnamed=e;
            }
            if(!Supports(info.ControlType,s) || (s.role!=null && s.role!=info.ControlType) ||
                info.ProcessId!=t.pid || !info.IsEnabled ||
                info.IsOffscreen || !Matches(info.Name,s.label)) continue;
            if(s.verb=="verify") return e;
            // Carry the reviewed parent through both pre-input reads and
            // result verification. An unqualified duplicate still fails.
            if(goal!=null && s.pinned!=null && s.role==ControlType.CheckBox &&
               !DisplayRoute(e,t,Topic(goal.label),Label(info.Name),s.tab)) continue;
            if(goal!=null && s.pinned!=null && s.role==ControlType.TreeItem) {
                string wanted=Topic(goal.label),item=Topic(s.label);
                if(s.verb=="select" && wanted!=item && !NamedRoute(e,t,wanted,item,false)) continue;
                if(s.verb=="expand" && Relevance(wanted,item)==0 && !NamedRoute(e,t,wanted,item,true)) continue;
            }
            Require(found==null,"Ambiguous control label.");
            found=e;
        }
        if(unnamed!=null) {
            Require(found==null,"Ambiguous control label.");
            Windows.Foundation.Rect region;
            string key=CheckboxIdentity(t,s,unnamed,out region);
            Require(s.visualIdentity==null || s.visualIdentity==key,"Checkbox context changed. No retry.");
            bool before=Done(unnamed,s);
            Require(ReadLabel(t,s.label,false,region)=="single","Native help and visible checkbox text must agree. No retry.");
            Require(CheckboxIdentity(t,s,unnamed,out region)==key && Done(unnamed,s)==before,
                    "Checkbox changed during verification. No retry.");
            s.visualIdentity=key;
            return unnamed;
        }
        Require(s.visualIdentity==null,"Unnamed checkbox changed. No retry.");
        if(found!=null && s.pinned!=null) Require(Id(found)==s.pinned,"Planned control changed.");
        return found;
    }
    static string Id(AutomationElement e) {
        return String.Join(".",e.GetRuntimeId());
    }
    static T Pattern<T>(AutomationElement e,AutomationPattern pattern) where T:class {
        object value;
        Require(e.TryGetCurrentPattern(pattern,out value),"Unsupported accessibility control.");
        return (T)value;
    }
    static bool Done(AutomationElement e,Step s) {
        switch(s.verb) {
            case "verify":return true;
            case "focus":return e.Current.HasKeyboardFocus;
            case "tab":case "select":return Pattern<SelectionItemPattern>(e,SelectionItemPattern.Pattern).Current.IsSelected;
            case "check":case "uncheck":
                var state=Pattern<TogglePattern>(e,TogglePattern.Pattern).Current.ToggleState;
                Require(state!=ToggleState.Indeterminate,"Indeterminate checkbox.");
                return (state==ToggleState.On)==(s.verb=="check");
            case "expand":case "collapse":
                var exp=Pattern<ExpandCollapsePattern>(e,ExpandCollapsePattern.Pattern).Current.ExpandCollapseState;
                Require(exp!=ExpandCollapseState.LeafNode,"Not an expandable item.");
                return exp==(s.verb=="expand"?ExpandCollapseState.Expanded:ExpandCollapseState.Collapsed);
            case "type":case "fill":
                var f=Pattern<ValuePattern>(e,ValuePattern.Pattern).Current;
                Require(!f.IsReadOnly && !e.Current.IsPassword,"Not an editable public field.");
                return f.Value==s.value;
            case "click":return false;
            default:throw new Pause("Unknown operation.");
        }
    }
    // Literal characters only, directed to an identified, focused native edit.
    // No SendInput, clipboard, shortcuts, Return, or replay after partial entry.
    static void TypeText(Target t,Step s,AutomationElement e,ValuePattern field) {
        var h=new IntPtr(e.Current.NativeWindowHandle);
        var name=new StringBuilder(128);
        if(h==IntPtr.Zero || GetClassName(h,name,128)==0 ||
                !Regex.IsMatch(name.ToString(),@"^(?:Edit$|WindowsForms\d+\.EDIT\.)",RegexOptions.IgnoreCase)) {
            Guard();field.SetValue(s.value);return;
        }
        Guard(); e.SetFocus();
        long focusLimit=watch.ElapsedMilliseconds+500;
        while(!e.Current.HasKeyboardFocus && watch.ElapsedMilliseconds<focusLimit) PauseBriefly();
        string typed="";
        foreach(char key in s.value) {
            Guard(); Identity(t);
            int pid;
            var state=e.Current;
            Require(key>=32 && key<=126 && IsChild(t.Handle,h) &&
                    GetWindowThreadProcessId(h,out pid)!=0 && pid==t.pid &&
                    new IntPtr(state.NativeWindowHandle)==h &&
                    !state.IsOffscreen && !state.IsPassword && state.IsEnabled &&
                    Matches(state.Name,s.label) && !field.Current.IsReadOnly,"Edit target changed.");
            Require(state.HasKeyboardFocus,"Field does not have keyboard focus.");
            Require(field.Current.Value==typed,"Contents changed during input.");
            IntPtr result;
            Guard();
            Require(SendMessageTimeout(h,0x102,new IntPtr((int)key),new IntPtr(1),0x22,250,out result)!=IntPtr.Zero,
                    "Text input unconfirmed. Check any partial text.");
            typed+=key;
        }
    }
    static string CheckboxIdentity(Target t,Step s,AutomationElement e,out Windows.Foundation.Rect region) {
        Guard(); Identity(t);
        var info=e.Current;
        var parent=TreeWalker.ControlViewWalker.GetParent(e);
        var h=new IntPtr(info.NativeWindowHandle);
        var r=info.BoundingRectangle;
        var origin=new POINT();
        RECT actual;
        Require(parent!=null && parent.Current.ControlType==ControlType.Group &&
            parent.Current.ProcessId==t.pid && parent.Current.IsEnabled && !parent.Current.IsOffscreen &&
            Eligible(parent.Current.Name) && parent.Current.BoundingRectangle.Contains(r) &&
            info.ProcessId==t.pid && info.ControlType==ControlType.CheckBox && info.IsEnabled &&
            !info.IsOffscreen && !info.IsPassword && String.IsNullOrWhiteSpace(info.Name) &&
            String.Equals(info.HelpText,s.label,StringComparison.OrdinalIgnoreCase) &&
            IsChild(t.Handle,h) && IsWindowVisible(h) && IsWindowEnabled(h) &&
            GetWindowRect(h,out actual) && actual.left==r.Left && actual.top==r.Top &&
            actual.right==r.Right && actual.bottom==r.Bottom &&
            r.Width>0 && r.Height>0 && ClientToScreen(t.Handle,ref origin),"Cannot establish native checkbox context.");
        // UIA reports physical pixels. PrintWindow paints in the target's DPI context.
        var tl=new POINT{x=(int)r.Left,y=(int)r.Top};
        var br=new POINT{x=(int)r.Right,y=(int)r.Bottom};
        Require(PhysicalToLogicalPointForPerMonitorDPI(t.Handle,ref tl) &&
                PhysicalToLogicalPointForPerMonitorDPI(t.Handle,ref br) &&
                PhysicalToLogicalPointForPerMonitorDPI(t.Handle,ref origin),"Cannot map native checkbox bounds.");
        region=new Windows.Foundation.Rect(tl.x-origin.x,tl.y-origin.y,br.x-tl.x,br.y-tl.y);
        return Id(e)+"|"+h+"|"+r+"|"+region+"|"+Id(parent)+"|"+parent.Current.Name+"|"+parent.Current.BoundingRectangle;
    }
    static void Act(Target t,Step s,AutomationElement e) {
        Identity(t);
        Windows.Foundation.Rect region;
        Require(e.Current.ProcessId==t.pid && Supports(e.Current.ControlType,s) && !e.Current.IsPassword && e.Current.IsEnabled &&
                !e.Current.IsOffscreen && (s.visualIdentity==null ? Matches(e.Current.Name,s.label) :
                    CheckboxIdentity(t,s,e,out region)==s.visualIdentity),"The control changed.");
        Guard();
        switch(s.verb) {
            case "focus": e.SetFocus();break;
            case "check":case "uncheck":
                var toggle=Pattern<TogglePattern>(e,TogglePattern.Pattern);
                Require(!Done(e,s),"Checkbox changed before input.");
                Guard();toggle.Toggle();break;
            case "expand":case "collapse":
                var node=Pattern<ExpandCollapsePattern>(e,ExpandCollapsePattern.Pattern);
                Guard();if(s.verb=="expand") node.Expand();else node.Collapse();break;
            case "tab":case "select":
                var item=Pattern<SelectionItemPattern>(e,SelectionItemPattern.Pattern);
                Guard();item.Select();break;
            case "click":
                var button=Pattern<InvokePattern>(e,InvokePattern.Pattern);
                Guard();button.Invoke();break;
            case "type":case "fill":
                var field=Pattern<ValuePattern>(e,ValuePattern.Pattern);
                Require(!field.Current.IsReadOnly && field.Current.Value=="","Only an empty edit field may be filled.");
                if(s.verb=="type") {TypeText(t,s,e,field);break;}
                Guard();field.SetValue(s.value);break;
            default:throw new Pause("Unexpected action.");
        }
        Guard();
    }
    static T Await<T>(Windows.Foundation.IAsyncOperation<T> operation) {
        foreach(var m in typeof(System.WindowsRuntimeSystemExtensions).GetMethods()) {
            if(m.Name=="AsTask" && m.IsGenericMethodDefinition && m.GetGenericArguments().Length==1 &&
                m.GetParameters().Length==1 && m.GetParameters()[0].ParameterType.Name.StartsWith("IAsyncOperation\u00601")) {
                var pending=(System.Threading.Tasks.Task<T>)m.MakeGenericMethod(typeof(T)).Invoke(null,new object[]{operation});
                return pending.GetAwaiter().GetResult();
            }
        }
        throw new Pause("Local OCR unavailable.");
    }
    static Windows.Foundation.Rect LineBounds(OcrLine line) {
        var bounds=line.Words[0].BoundingRect;
        foreach(var word in line.Words) bounds.Union(word.BoundingRect);
        return bounds;
    }
    // A window-only render, never the desktop. Vision can verify a label only.
    static string ReadLabel(Target t,string label,bool allowPair,Windows.Foundation.Rect? region=null) {
        Guard(); Identity(t);
        var root=AutomationElement.FromHandle(t.Handle);
        Require(root.FindFirst(TreeScope.Descendants,new PropertyCondition(AutomationElement.IsPasswordProperty,true))==null,
                "Password control present. No image taken.");
        RECT rect;
        Require(GetClientRect(t.Handle,out rect) && rect.right>0 && rect.bottom>0 &&
            rect.right<=4096 && rect.bottom<=4096 && (long)rect.right*rect.bottom<=10000000,"Unsupported window size.");
        var engine=OcrEngine.TryCreateFromLanguage(new Windows.Globalization.Language("en-US")) ??
                   OcrEngine.TryCreateFromUserProfileLanguages();
        Require(engine!=null,"Local OCR unavailable.");
        using(var bitmap=new Bitmap(rect.right,rect.bottom,System.Drawing.Imaging.PixelFormat.Format32bppRgb))
        using(var mem=new MemoryStream())
        using(var stream=new InMemoryRandomAccessStream()) {
            using(var g=Graphics.FromImage(bitmap)) {
                IntPtr dc=g.GetHdc();
                try { Guard();Require(PrintWindow(t.Handle,dc,3),"Window image unavailable."); }
                finally { g.ReleaseHdc(dc); }
            }
            Guard(); Identity(t);
            bitmap.Save(mem,ImageFormat.Png);
            using(var writer=new DataWriter(stream)) {
                writer.WriteBytes(mem.ToArray());
                Await(writer.StoreAsync());writer.DetachStream();
            }
            stream.Seek(0);
            var decoder=Await(BitmapDecoder.CreateAsync(stream));
            using(var pixels=Await(decoder.GetSoftwareBitmapAsync(BitmapPixelFormat.Bgra8,BitmapAlphaMode.Premultiplied))) {
                var result=Await(engine.RecognizeAsync(pixels));
                Guard(); Identity(t);
                if(region.HasValue) {
                    var box=region.Value;
                    if(box.X<0 || box.Y<0 || box.Right>rect.right || box.Bottom>rect.bottom) return null;
                    int hits=0;
                    foreach(var line in result.Lines) {
                        if(line.Words.Count==0) continue;
                        var bounds=LineBounds(line);
                        if(box.Right<=bounds.Left || box.Bottom<=bounds.Top || box.Left>=bounds.Right || box.Top>=bounds.Bottom) continue;
                        var caption=new StringBuilder();
                        for(int wi=0;wi<line.Words.Count;wi++) {
                            var word=line.Words[wi];
                            var r=word.BoundingRect;
                            // Windows OCR can attach the leading square to the caption.
                            if(wi==0 && word.Text.Length==1 && Math.Abs(r.Left-box.Left)<=4 &&
                               Math.Abs(r.Width-r.Height)<=5 && r.Width<=box.Height/3 &&
                               Math.Abs(r.Top+r.Height/2-box.Top-box.Height/2)<=5) continue;
                            if(box.Left>r.Left || box.Top>r.Top || box.Right<r.Right || box.Bottom<r.Bottom) return null;
                            if(caption.Length!=0) caption.Append(' ');
                            caption.Append(word.Text);
                        }
                        if(caption.Length==0) continue;
                        if(!String.Equals(caption.ToString(),label,StringComparison.OrdinalIgnoreCase)) return null;
                        hits++;
                    }
                    return hits==1?"single":null;
                }
                foreach(var line in result.Lines)
                    if(Matches(line.Text,label)) return "single";
                // OCR can estimate slight skew even on a horizontal Windows canvas.
                if(allowPair && Math.Abs(result.TextAngle.GetValueOrDefault())<=2) {
                    string match=null;
                    for(int i=1;i<result.Lines.Count;i++) {
                        var first=result.Lines[i-1];
                        var second=result.Lines[i];
                        if(!String.Equals(first.Text+" "+second.Text,label,StringComparison.OrdinalIgnoreCase)
                           || first.Words.Count==0 || second.Words.Count==0) continue;
                        var a=LineBounds(first);
                        var b=LineBounds(second);
                        double h=Math.Max(a.Height,b.Height);
                        if(h<8 || Math.Min(a.Height,b.Height)<0.65*h || Math.Abs(a.X-b.X)>0.5*h ||
                           b.Y<a.Bottom || b.Y-a.Bottom>h) continue;
                        Require(match==null,"Multiple matching text blocks. Review manually.");
                        match=i+"|"+first.Text+"|"+a.ToString()+"|"+b.ToString();
                    }
                    return match;
                }
            }
        }
        return null;
    }
    static void PauseBriefly() { Guard();Thread.Sleep(60);Guard(); }
    static string Execute(Target t,Step s,int index,Step goal=null) {
        Switch(t);
        // Resolve the next action from current state. The only optional detour
        // is into a named, reviewed parent. Never explore unrelated controls.
        var container=Container(s);
        bool opened=container!=null && s.pinned==null && Execute(t,container,index)=="changed";
        long limit=watch.ElapsedMilliseconds+3000;
        string changed=null;
        int stale=0;
        int refreshes=0;
        bool attemptedOcr=false;
        while(watch.ElapsedMilliseconds<limit) {
            Guard();
            try {
                var e=Find(t,s,goal);
                // A display toggle can relabel itself. Re-run the reviewed
                // objective, never a text similarity search or another toggle.
                if(e==null && goal!=null && s.role==ControlType.CheckBox &&
                   (s.verb=="check" || s.verb=="uncheck") && refreshes<2) {
                    ++refreshes;
                    var observed=Choose(t,goal,s.tab);
                    if(observed!=null && observed.final && observed.action.role==s.role &&
                       observed.action.pinned==s.pinned && observed.action.verb==s.verb) {
                        var again=Choose(t,goal,s.tab);
                        if(again!=null && again.final && again.action.role==s.role &&
                           again.action.pinned==s.pinned && again.action.verb==s.verb &&
                           again.action.label==observed.action.label) {
                            s.label=again.action.label;
                            e=Find(t,s,goal);
                        }
                    }
                    if(e==null && refreshes==2)
                        throw new Pause(changed==null?"Display control changed before input. Review again.":
                            "Display state unconfirmed. Target changed after input. No retry.");
                }
                if(e==null) {
                    if(s.verb=="verify" && !attemptedOcr && watch.ElapsedMilliseconds>limit-2300) {
                        attemptedOcr=true;
                        // Two-line evidence is read-only. It cannot unlock another action.
                        bool standalone=task.steps.Length==1 && container==null && index==0;
                        string evidence=ReadLabel(t,s.label,standalone);
                        if(evidence=="single") return "ocr";
                        if(evidence!=null) {
                            PauseBriefly();
                            Require(ReadLabel(t,s.label,true)==evidence,"Text layout changed. Review manually.");
                            return "ocr";
                        }
                    }
                    PauseBriefly();continue;
                }
                if(Done(e,s)) {
                    Guard(); Identity(t);
                    if(changed!=null) Require(changed==Id(e),"Control replaced after input.");
                    return changed!=null || opened?"changed":s.verb=="verify"?"visible":"already";
                }
                if(changed!=null || s.verb=="verify") { PauseBriefly(); continue; }
                string id=Id(e);
                var fresh=Find(t,s,goal);
                if(fresh==null || Id(fresh)!=id || Done(fresh,s)) {
                    Require(++stale<=2,"Control kept changing."); PauseBriefly();continue;
                }
                if(s.verb=="click") {
                    var next=task.steps[index+1];
                    Require(next.verb=="verify" && next.target==s.target && Find(t,next)==null,
                            "Navigation needs a new visible label.");
                }
                changed=id; // Never replay an uncertain mutation.
                Act(t,s,fresh);
                if(s.verb=="click") {
                    var next=task.steps[index+1];
                    while(watch.ElapsedMilliseconds<limit) {
                        if(Find(t,next)!=null) { Guard();return "changed"; }
                        PauseBriefly();
                    }
                    throw new Pause("Navigation unconfirmed. No retry.");
                }
                PauseBriefly();
            } catch(ElementNotAvailableException) {
                Require(changed==null && ++stale<=2,"Control disappeared. No retry.");
                PauseBriefly();
            }
        }
        if(attemptedOcr) throw new Pause("Text not confirmed by accessibility or local OCR. Check the visible wording and layout.");
        throw new Pause(changed==null?"No unique supported match.":"Result unconfirmed. No retry.");
    }
    [MTAThread]
    static int Main() {
        SetProcessDPIAware();
        try {
            Console.WriteLine("ready");
            task=new JavaScriptSerializer().Deserialize<TaskSpec>(Console.ReadLine());
            active=new IntPtr(task.owner);
            Require(task.steps.Length>=1 && task.steps.Length<=10 && task.windows.Length<=3,"Invalid scope.");
            for(int i=0;i<task.steps.Length;i++) {
                var s=task.steps[i];
                var answer=IsGoal(s)?Pursue(task.windows[s.target],s):Execute(task.windows[s.target],s,i);
                Guard();
                Console.WriteLine(answer);
            }
            return 0;
        } catch(Pause e) { Console.WriteLine("Paused. "+e.Message); }
        catch(Exception) { Console.WriteLine("Paused. Accessibility or window state unavailable."); }
        return 1;
    }
}
