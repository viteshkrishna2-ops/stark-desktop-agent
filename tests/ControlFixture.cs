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
        var overview=new TabPage("Overview") {BackColor=Color.White};
        tabs.TabPages.Add(overview);
        if(args[0].StartsWith("Canvas")) {
            var box=new GroupBox {Text="Map layers",Bounds=new Rectangle(285,30,380,290)};
            var status=new Label {AutoSize=true,Location=new Point(28,233)};
            foreach(int y in new[]{40,135}) {
                string help=y==40 || args[0]=="CanvasTwin"?"Show labels":"Show legend";
                string paint=y==40 && args[0]=="CanvasConflict"?"Show headers":help;
                var option=new CheckBox {AccessibleName="",Bounds=new Rectangle(20,y,320,70)};
                if(args[0]!="CanvasBlank") {
                    option.AccessibleDescription=help;
                    option.QueryAccessibilityHelp+=(sender,e)=>e.HelpString=help;
                }
                option.Paint+=(sender,e)=>{
                    using(var f=new Font("Arial",20))
                        e.Graphics.DrawString(paint,f,Brushes.Black,48,18);
                };
                option.CheckedChanged+=delegate {
                    status.Text=help+(option.Checked?" enabled":" disabled");
                    if(args[0]=="CanvasStale") {
                        paint="Show headers";
                        option.Invalidate();
                    }
                };
                box.Controls.Add(option);
            }
            box.Controls.Add(status);
            overview.Controls.Add(box);
        }
        overview.Paint+=(sender,e)=>{
            using(var f=new Font("Arial",26,FontStyle.Regular)) {
                e.Graphics.DrawString("Coastal route",f,Brushes.Black,50,50);
                e.Graphics.DrawString("North gate",f,Brushes.Black,50,94);
                e.Graphics.DrawString("South gate",f,Brushes.Black,50,245);
            }
        };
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
        if(args[0].StartsWith("Regions")) {
            var maps=new TabPage("Maps");
            var studio=new TabPage("Studio");
            var archive=new TabPage("Archive");
            tabs.TabPages.AddRange(new[]{maps,studio,archive});
            foreach(bool second in new[]{false,true}) {
                int x=second?330:10;
                var layer=new GroupBox {Text=second?"Rivers":"Roads",Bounds=new Rectangle(x,10,300,140)};
                var labels=new CheckBox {Text="Show labels",Bounds=new Rectangle(15,30,180,30)};
                var state=new Label {Bounds=new Rectangle(15,75,230,30)};
                labels.CheckedChanged+=delegate {
                    state.Text=layer.Text+(labels.Checked?" visible":" hidden");
                    if(args[0]=="RegionsDrift") layer.Text="Changed";
                };
                layer.Controls.AddRange(new Control[]{labels,state});
                maps.Controls.Add(layer);
                var panel=new GroupBox {Text=second?"Canvas":"Timeline",Bounds=new Rectangle(x,10,290,240)};
                var tools=new GroupBox {Text="Layout",Bounds=new Rectangle(15,30,245,130)};
                var grid=new CheckBox {Text="Display gridlines",Checked=true,Bounds=new Rectangle(15,25,180,30)};
                grid.CheckedChanged+=delegate {grid.Text=grid.Checked?"Display gridlines":"Show gridlines";};
                tools.Controls.Add(grid);
                panel.Controls.Add(tools);
                studio.Controls.Add(panel);
                var region=new GroupBox {Text=second?"East":"West",Bounds=new Rectangle(x,10,290,270)};
                var catalog=new TreeView {Dock=DockStyle.Fill};
                catalog.Nodes.Add("Birds").Nodes.Add("Cranes");
                region.Controls.Add(catalog);
                archive.Controls.Add(region);
            }
        }
        Application.Run(form);
    }
}
