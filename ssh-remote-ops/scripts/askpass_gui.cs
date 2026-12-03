using System;
using System.Drawing;
using System.Text;
using System.Windows.Forms;

// SSH 图形口令助手（SSH_ASKPASS）
// 由 scripts/askpass_setup.py 用 .NET Framework 自带的 csc.exe 编译成 askpass.exe。
// ssh 在 SSH_ASKPASS_REQUIRE=force 时会调用本程序并把提示文本作为第一个参数传入；
// 用户在弹出的置顶窗口输入密码/验证码，程序把输入写到 stdout 交给 ssh。
// 不写日志、不落盘、不含任何凭证。
class AskpassForm : Form
{
    private readonly TextBox _box;
    public string Value { get { return _box.Text; } }

    public AskpassForm(string prompt, bool secret)
    {
        Text = "SSH 认证";
        FormBorderStyle = FormBorderStyle.FixedDialog;
        StartPosition = FormStartPosition.CenterScreen;
        TopMost = true;
        ShowInTaskbar = true;
        MaximizeBox = false;
        MinimizeBox = false;
        ClientSize = new Size(480, 148);
        var label = new Label
        {
            Text = prompt,
            Bounds = new Rectangle(16, 16, 448, 44),
            Font = new Font("Microsoft YaHei UI", 10F),
            TextAlign = ContentAlignment.MiddleLeft
        };
        _box = new TextBox
        {
            Bounds = new Rectangle(16, 68, 340, 26),
            UseSystemPasswordChar = secret,
            Font = new Font("Consolas", 11F)
        };
        var ok = new Button { Text = "确定", Bounds = new Rectangle(368, 66, 96, 30) };
        ok.Click += delegate { DialogResult = DialogResult.OK; };
        Controls.AddRange(new Control[] { label, _box, ok });
        AcceptButton = ok;
        Shown += delegate { Activate(); _box.Focus(); };
    }
}

class Askpass
{
    [STAThread]
    static int Main(string[] args)
    {
        string prompt = args.Length > 0 ? args[0] : "Password:";
        bool secret = !(prompt.IndexOf("verification", StringComparison.OrdinalIgnoreCase) >= 0
                        || prompt.IndexOf("code", StringComparison.OrdinalIgnoreCase) >= 0);
        using (var form = new AskpassForm(prompt, secret))
        {
            if (form.ShowDialog() != DialogResult.OK) return 1;
            var stdout = Console.OpenStandardOutput();
            var bytes = Encoding.UTF8.GetBytes(form.Value + "\n");
            stdout.Write(bytes, 0, bytes.Length);
            stdout.Flush();
        }
        return 0;
    }
}
