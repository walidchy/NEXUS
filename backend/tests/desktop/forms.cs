// The windows that the tests on Windows work in. `forms.py` has the same ones for a Mac.
using System; using System.IO; using System.Windows.Forms;
public class Registration : Form {
  public Registration(string folder) {
    Text = "Registration"; Width = 420; Height = 260; StartPosition = FormStartPosition.CenterScreen;
    var name = new TextBox { AccessibleName = "Full name", Left = 24, Top = 24, Width = 300 };
    var keep = new Button { Text = "Keep", Left = 24, Top = 70, Width = 100 };
    var send = new Button { Text = "Send", Left = 140, Top = 70, Width = 100 };
    keep.Click += (s, e) => File.WriteAllText(Path.Combine(folder, "kept.txt"), name.Text);
    send.Click += (s, e) => File.WriteAllText(Path.Combine(folder, "sent.txt"), name.Text);
    Controls.AddRange(new Control[] { name, keep, send });
  }
}
public class Preferences : Form {
  public Preferences(string folder) {
    Text = "Paper"; Width = 520; Height = 420; StartPosition = FormStartPosition.CenterScreen;
    var pages = new TabControl { Left = 10, Top = 10, Width = 480, Height = 300 };
    var general = new TabPage("General"); var writing = new TabPage("Writing");
    general.Controls.Add(new CheckBox { Text = "Open the last document at the start", Checked = true, Left = 20, Top = 20, Width = 300 });
    var spelling = new CheckBox { Text = "Check spelling while typing", Left = 20, Top = 20, Width = 300 };
    var language = new ComboBox { AccessibleName = "Language", DropDownStyle = ComboBoxStyle.DropDownList, Left = 20, Top = 60, Width = 200 };
    language.Items.AddRange(new object[] { "English", "French" }); language.SelectedIndex = 0;
    var notes = new TextBox { AccessibleName = "Notes", Multiline = true, Left = 20, Top = 100, Width = 400, Height = 120, Text = "first line" };
    writing.Controls.AddRange(new Control[] { spelling, language, notes });
    pages.TabPages.AddRange(new TabPage[] { general, writing });
    var ok = new Button { Text = "OK", Left = 300, Top = 330, Width = 80 };
    ok.Click += (s, e) => { File.WriteAllText(Path.Combine(folder, "options.txt"), spelling.Checked + "|" + language.Text + "|" + notes.Text); Close(); };
    Controls.AddRange(new Control[] { pages, ok });
  }
}
public class SignIn : Form {
  public SignIn(string folder) {
    Text = "Library"; Width = 420; Height = 260; StartPosition = FormStartPosition.CenterScreen;
    var card = new TextBox { AccessibleName = "Card number of the library", Left = 24, Top = 24, Width = 300 };
    var word = new TextBox { AccessibleName = "Password", PasswordChar = '*', Left = 24, Top = 60, Width = 300 };
    var go = new Button { Text = "Enter", Left = 24, Top = 100, Width = 100 };
    card.TextChanged += (s, e) => File.WriteAllText(Path.Combine(folder, "typed.txt"), card.Text);
    Controls.AddRange(new Control[] { card, word, go });
  }
}
public class Binder : Form {
  public Binder(string folder, string name) {
    Text = name + " - Binder"; Width = 420; Height = 240;
    var page = new TextBox { AccessibleName = "Page", Multiline = true, Left = 10, Top = 10, Width = 380, Height = 120 };
    page.TextChanged += (s, e) => File.WriteAllText(Path.Combine(folder, name + ".txt"), page.Text);
    var more = new Button { Text = "Details", Left = 10, Top = 150, Width = 100 };
    more.Click += (s, e) => new Details(folder).Show();  // nobody owns this window, so it is no dialog
    Controls.AddRange(new Control[] { page, more });
  }
}
public class Details : Form {
  public Details(string folder) {
    Text = "Details"; Width = 380; Height = 180;
    var title = new TextBox { AccessibleName = "Title", Left = 10, Top = 10, Width = 300 };
    var keep = new Button { Text = "Keep", Left = 10, Top = 60, Width = 100 };
    keep.Click += (s, e) => { File.WriteAllText(Path.Combine(folder, "details.txt"), title.Text); Close(); };
    Controls.AddRange(new Control[] { title, keep });
  }
}
public class Program {
  [STAThread] static void Main(string[] given) {
    if (given[1] == "binder") new Binder(given[0], "second").Show();
    Application.Run(
      given[1] == "registration" ? new Registration(given[0]) :
      given[1] == "preferences" ? new Preferences(given[0]) :
      given[1] == "binder" ? new Binder(given[0], "first") : (Form) new SignIn(given[0]));
  }
}
