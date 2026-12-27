import click

from .extensions import db


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """创建数据库表结构。"""
        from .services.language_rules import ensure_default_language_rules
        from .services.schema import ensure_schema_extensions

        db.create_all()
        ensure_schema_extensions()
        ensure_default_language_rules()
        click.echo("数据库表结构已创建，默认开发语言监控规则已就绪。")

    @app.cli.command("seed-demo")
    @click.option("--reset", is_flag=True, help="先清空现有数据再写入演示数据")
    def seed_demo(reset):
        """写入一套可直接浏览的演示数据。"""
        from .seed import seed_demo_data

        try:
            stats = seed_demo_data(reset=reset)
        except RuntimeError as exc:
            click.echo(str(exc))
            return
        click.echo(
            "演示数据已写入：{servers} 台服务器、{systems} 个系统、{sessions} 个变更会话、{alerts} 条告警、{notifications} 条通知记录。".format(
                **stats
            )
        )