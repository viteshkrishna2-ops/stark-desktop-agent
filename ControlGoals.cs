using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Automation;

// The language layer supplies outcomes, never coordinates or a list of commands.
// All ranking, state reads and action selection stay in the single approved helper.
partial class ControlUI {
    class Candidate {
        public Step action;
        public int rank;
        public bool final;
    }
    static int goalActions;
    static bool IsGoal(Step s) {
        return s.verb=="show" || s.verb=="hide" || s.verb=="search" || s.verb=="filter";
    }
    // Equivalences describe subjects, not app titles or instructions. Never
    // use substring similarity to choose between controls with different names.
    static string Topic(string label) {
        string value=Label(label).ToLowerInvariant().Replace("-"," ");
        value=Regex.Replace(value,@"\b(?:my|installed|the|please|panel|section|page|tab|details|information|list|options)\b"," ");
        value=Regex.Replace(value,@"\s+"," ").Trim();
        value=Regex.Replace(value,@"\b(devices|adapters|reports|totals|printers|drives|disks|services|connections|ports)\b",
            m=>m.Value.Substring(0,m.Value.Length-1));
        switch(value) {
            case "advanced view":return "advanced";
            case "audio":case "audio hardware":case "audio device":case "sound hardware":
            case "sound":case "sound device":return "sound device";
            case "graphics":case "graphics hardware":case "graphics adapter":case "video adapter":
            case "video output":case "display adapter":case "gpu":return "display";
            case "network interface":case "network hardware":case "network device":return "network adapter";
            case "hard disk":case "hard drive":case "physical disk":case "disk drive":return "disk";
            case "optical drive":case "cd rom":return "cd rom";
            case "overview of the system":case "system overview":return "system summary";
            default:return value;
        }
    }
    // Relationships only influence which visible branch to inspect, never
    // success. An expanded branch cannot count as reaching its requested child.
    static int Relevance(string goal,string branch) {
        if(goal.StartsWith(branch+" ",StringComparison.Ordinal)) return 55;
        switch(goal) {
            case "network adapter":case "adapter":case "protocol":
                if(branch=="network") return 50;
                break;
            case "drive":case "disk":case "storage volume":
                if(branch=="storage") return 50;
                break;
            case "service":case "running tasks":case "startup programs":case "system drivers":
            case "environment variables":case "loaded modules":
                return branch=="software environment" || branch=="software"?35:0;
            case "display":case "sound device":case "printer":case "keyboard":case "usb":
            case "cd rom":case "port":case "storage":case "network":case "input":break;
            default:return 0;
        }
        return branch=="components" || branch=="hardware"?30:0;
    }
    static bool Eligible(string name) {
        return Regex.IsMatch(name,@"^[a-zA-Z0-9][a-zA-Z0-9 ()_.-]{0,58}$") &&
            !Regex.IsMatch(name,@"(?i)\b(?:account|checkout|password|credential|private|payment|delete|purchase|send|submit|share|install|reset|publish|security|privacy|login|connect|allow|grant|apply|save|sync|upload|download|admin|permission|permissions|billing|execute|run|start|settings|shutdown|restart|consent|command|script|secret|pin|token|email|mail|chat)\b|[0-9]{5}");
    }
    static bool DisplayOption(string name) {
        return Regex.IsMatch(name,@"(?i)^(?:advanced view|(?:show|display|include) (?:totals?|subtotals?|headers?|footers?|grid lines|gridlines|labels|preview|line numbers|details|legend|status bar|toolbar))$");
    }
    static bool SearchField(string name) {
        return Regex.IsMatch(name,@"(?i)^(?:search(?: for| by name)?|find(?: what)?)$");
    }
    // Match contiguous visible ancestors only. A prefix can authorize
    // expansion, but selection always requires the complete requested path.
    static bool NamedRoute(AutomationElement node,Target t,string goal,string name,bool prefix) {
        if(prefix ? !goal.Contains(" "+name+" ") : !goal.EndsWith(" "+name,StringComparison.Ordinal)) return false;
        bool tree=node.Current.ControlType==ControlType.TreeItem;
        bool crossedTree=false;
        for(int depth=0;depth<3;depth++) {
            Guard();
            node=TreeWalker.ControlViewWalker.GetParent(node);
            if(node==null) return false;
            var info=node.Current;
            if(info.ProcessId!=t.pid || info.IsOffscreen || !info.IsEnabled || info.IsPassword) return false;
            // A native tree container separates the branch from its named group.
            // Never skip a named container or cross another window or tab.
            if(tree && !crossedTree && info.ControlType==ControlType.Tree &&
               String.IsNullOrWhiteSpace(info.Name)) {
                crossedTree=true;
                continue;
            }
            if(depth>=2 && !crossedTree) return false;
            if(info.ControlType!=ControlType.Group &&
               !(tree && !crossedTree && info.ControlType==ControlType.TreeItem)) return false;
            string label=Label(info.Name);
            if(!Eligible(label)) return false;
            string part=Topic(label);
            if(part.Length==0) return false;
            name=part+" "+name;
            if(prefix ? goal.StartsWith(name+" ",StringComparison.Ordinal) : goal==name) return true;
        }
        return false;
    }
    static bool DisplayRoute(AutomationElement e,Target t,string wanted,string name,string context) {
        string opt=Topic(Regex.Replace(name,@"(?i)^(show|display|include) ",""));
        return opt.Length>0 && (wanted==opt ||
            (!String.IsNullOrEmpty(context) && wanted==Topic(context)+" "+opt) ||
            NamedRoute(e,t,wanted,opt,false));
    }
    static Candidate Choose(Target t,Step goal,string context) {
        Guard();Identity(t);
        var root=AutomationElement.FromHandle(t.Handle);
        Require(root.Current.ProcessId==t.pid,"Unexpected automation root.");
        var visible=root.FindAll(TreeScope.Descendants,
            new PropertyCondition(AutomationElement.IsOffscreenProperty,false));
        Require(visible.Count<=1200,"Too many visible controls.");
        string wanted=Topic(goal.label);
        Require(wanted.Length>0,"Name a more specific topic.");
        Candidate best=null;
        bool tied=false;
        foreach(AutomationElement e in visible) {
            Guard();
            var info=e.Current;
            Require(!info.IsPassword,"Password control present. Use manual review.");
            var role=info.ControlType;
            if(info.ProcessId!=t.pid || !info.IsEnabled || info.IsOffscreen ||
                (role!=ControlType.TabItem && role!=ControlType.CheckBox &&
                 role!=ControlType.TreeItem && role!=ControlType.Edit &&
                 !(goal.verb=="search" && role==ControlType.Document))) continue;
            string name=Label(info.Name);
            if(!Eligible(name)) continue;
            string item=Topic(name);
            if(item.Length==0) continue;
            int rank=0;
            bool final=false;
            string verb=null;
            if(role==ControlType.TabItem && context==null && !String.IsNullOrEmpty(goal.tab)) {
                if(Matches(name,goal.tab)) {rank=200;verb="tab";}
            } else if(context==null && !String.IsNullOrEmpty(goal.tab)) {
                continue;
            } else if(goal.verb=="filter" || goal.verb=="search") {
                // Some native RichEdit search boxes expose the Document role.
                // Permit focus only, never a value read, write or submission.
                if((role==ControlType.Edit || role==ControlType.Document) && info.IsKeyboardFocusable &&
                        (goal.verb=="filter"?Regex.IsMatch(name,@"(?i)^filter(?: by| text)?$"):SearchField(name))) {
                    rank=100;verb=goal.verb=="filter"?"fill":"focus";final=true;
                } else if(goal.verb=="search" && role==ControlType.CheckBox &&
                          Matches(name,"Advanced view") && !Done(e,new Step{verb="check"})) {
                    rank=25;verb="check";
                }
            } else if(role==ControlType.CheckBox && DisplayOption(name)) {
                if(DisplayRoute(e,t,wanted,name,context)) {
                    rank=100;verb=goal.verb=="hide"?"uncheck":"check";final=true;
                }
            } else if(role==ControlType.TabItem && context==null) {
                if(wanted==item && goal.verb=="show") {rank=100;verb="tab";final=true;}
                else if(wanted.StartsWith(item+" ",StringComparison.Ordinal)) {rank=60;verb="tab";}
            } else if(role==ControlType.TreeItem && goal.verb=="show") {
                if(wanted==item || NamedRoute(e,t,wanted,item,false)) {
                    rank=100;verb="select";final=true;
                } else {
                    int related=Relevance(wanted,item);
                    if(related==0 && NamedRoute(e,t,wanted,item,true)) related=55;
                    if(related>0 && Pattern<ExpandCollapsePattern>(e,ExpandCollapsePattern.Pattern)
                        .Current.ExpandCollapseState==ExpandCollapseState.Collapsed) {
                        rank=related;verb="expand";
                    }
                }
            }
            if(rank==0 || (best!=null && rank<best.rank)) continue;
            if(best!=null && rank==best.rank) { tied=true;continue; }
            tied=false;
            best=new Candidate {rank=rank,final=final,
                action=new Step {verb=verb,label=name,value=goal.value,role=role,pinned=Id(e),tab=context}};
        }
        Guard();Identity(t);
        Require(!tied,"Several controls match the goal. Specify a more precise target.");
        return best;
    }
    static string Pursue(Target t,Step goal) {
        Switch(t);
        var used=new HashSet<string>();
        string context=null;
        bool changed=false;
        int stale=0;
        while(goalActions<10 && used.Count<5) {
            long deadline=watch.ElapsedMilliseconds+1800;
            Candidate next=null;
            do {
                try {
                    next=Choose(t,goal,context);
                    if(next!=null) {
                        // Replan once more from a fresh observation, including
                        // alternatives of other roles, before granting one step.
                        var fresh=Choose(t,goal,context);
                        if(fresh!=null && fresh.action.pinned==next.action.pinned &&
                            fresh.action.verb==next.action.verb && fresh.action.label==next.action.label &&
                            fresh.final==next.final) break;
                        Require(++stale<=2,"Available controls kept changing.");
                        next=null;
                    }
                } catch(ElementNotAvailableException) {
                    Require(++stale<=2,"Control disappeared before use.");
                    next=null;
                }
                PauseBriefly();
            } while(watch.ElapsedMilliseconds<deadline);
            Require(next!=null,"No unique route to the requested result. Name a more precise topic.");
            Step step=next.action;
            Require(used.Add(step.pinned),"Control already visited. No retry.");
            string outcome=Execute(t,step,-1,next.final || step.verb=="expand"?goal:null);
            Guard();Identity(t);
            ++goalActions;
            if(outcome=="changed") changed=true;
            Console.WriteLine("via "+step.verb+" "+step.label);
            if(next.final) return changed?"changed":"already";
            if(step.verb=="tab") context=step.label;
        }
        throw new Pause("Reached the reviewed navigation limit.");
    }
}
