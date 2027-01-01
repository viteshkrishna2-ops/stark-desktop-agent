using System;
using System.Drawing;
using System.Windows.Forms;

// Separate app with no Stark adapter. Exercises changing controls and a painted label.
class ControlFixture : Form {
    protected override void WndProc(ref Message m) {
        if(m.Msg==0x8001) { WindowState=FormWindowState.Minimized;return; }
        base.WndProc(ref m);
    }
    [STAThread]
    static void Main(string[] args) {
        Application.EnableVisualStyles();
        var form=new ControlFixture { Text="Stark control test "+args[0], ClientSize=new Size(700,450) };
        if(args.Length>1) {
            form.FormBorderStyle=FormBorderStyle.None;
            form.Bounds=Screen.PrimaryScreen.Bounds;
            form.StartPosition=FormStartPosition.Manual;
        }
        var tabs=new TabControl { Dock=DockStyle.Fill };
        form.Controls.Add(tabs);
        tabs.TabPages.Add("Overview");
        var report=new TabPage("Reports") { BackColor=Color.White };
        tabs.TabPages.Add(report);
        var trips=new TabPage("Expeditions");
        var tree=new TreeView {Dock=DockStyle.Fill, HideSelection=false};
        tree.Nodes.Add("Arctic").Nodes.Add("Murres");
        tree.Nodes.Add("Coast").Nodes.Add("Puffins");
        tree.Nodes.Add("Bay").Nodes.Add("Puffins");
        tree.Nodes.Add("North").Nodes.Add("Marsh").Nodes.Add("Herons");
        tree.Nodes.Add("South").Nodes.Add("Marsh").Nodes.Add("Herons");
        trips.Controls.Add(tree);
        var path=new Label {Dock=DockStyle.Bottom,Height=25};
        tree.AfterSelect+=delegate {path.Text=tree.SelectedNode.FullPath.Replace(tree.PathSeparator," / ");};
        trips.Controls.Add(path);
        tabs.TabPages.Add(trips);
        var check=new CheckBox { Text="Include totals",AutoSize=true,Location=new Point(30,30) };
        var totals=new Label {Text="Totals shown",AutoSize=true,Visible=false,Location=new Point(30,80)};
        var edit=new TextBox { AccessibleName="Filter",Location=new Point(40,130),Width=180 };
        var next=new Button {Text="Next",Location=new Point(40,190)};
        var done=new Label {Text="Details ready",Visible=false,AutoSize=true,Location=new Point(170,196)};
        var delay=new Timer {Interval=300};
        check.CheckedChanged+=delegate { if(check.Checked) delay.Start();else totals.Visible=false; };
        if(args[0].StartsWith("Refresh") || args[0]=="Drift") {
            check.CheckedChanged+=delegate {
                check.Text=args[0]=="Drift"?"Display headers":check.Checked?"Display totals":"Include totals";
            };
        }
        delay.Tick+=delegate { delay.Stop();totals.Visible=check.Checked; };
        next.Click+=delegate { done.Visible=true; };
        report.Controls.AddRange(new Control[]{check,totals,edit,next,done});
        foreach(int y in new[]{35,75})
            report.Controls.Add(new CheckBox {Text="Duplicate",AutoSize=true,Location=new Point(350,y)});
        report.Paint+=(sender,e)=>{
            using(var f=new Font("Segoe UI",30,FontStyle.Bold))
                e.Graphics.DrawString("Local preview",f,Brushes.Black,32,268);
        };
        Application.Run(form);
    }
}
