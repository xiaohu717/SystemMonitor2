from app.services.output_encoding import decode_output


def test_decode_output_keeps_utf8_chinese():
    text = "[1/5] 停止已有检测代理进程与计划任务..."
    assert decode_output(text.encode("utf-8")) == text


def test_decode_output_handles_gbk_chinese_windows_output():
    text = "[2/5] 准备检测代理程序...\n已使用安装包内置的检测代理程序。"
    assert decode_output(text.encode("gbk")) == text


def test_decode_output_handles_gbk_pair_that_is_valid_utf8_mojibake():
    text = "停止"
    assert decode_output(text.encode("gbk")) == text


def test_decode_output_strips_and_accepts_strings():
    assert decode_output("  安装完成  ") == "安装完成"
    assert decode_output(None) == ""
