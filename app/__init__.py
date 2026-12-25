from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, session, url_for
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect

from app.config import Config
from app.models import GymSettings, db
from app.utils import format_date_indian, format_inr, ist_today

csrf = CSRFProtect()
migrate = Migrate()


def create_app(config_object=None):
    load_dotenv()

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object or Config)

    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        app.config["SQLALCHEMY_DATABASE_URI"] = Config.get_database_uri(app.instance_path)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    # Register Jinja filters and globals
    app.jinja_env.filters["inr"] = format_inr
    app.jinja_env.filters["indate"] = format_date_indian

    @app.context_processor
    def inject_globals():
        gym = None
        if request.endpoint and request.endpoint != "main.health" and not request.endpoint.startswith("static"):
            try:
                gym = GymSettings.get_solo()
            except Exception:
                gym = None
        return {
            "today": ist_today(),
            "gym_settings": gym,
        }

    # Global auth guard: every page and file except login, static, and /health requires login
    @app.before_request
    def require_login_globally():
        endpoint = request.endpoint or ""
        if endpoint in ("auth.login", "main.health") or endpoint.startswith("static"):
            return None
        if not session.get("owner_id"):
            return redirect(url_for("auth.login", next=request.full_path))
        return None

    # Register blueprints
    from app.auth import auth_bp
    from app.routes.main import main_bp
    from app.routes.members import members_bp
    from app.routes.memberships import memberships_bp
    from app.routes.reports import reports_bp
    from app.routes.settings import settings_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(members_bp)
    app.register_blueprint(memberships_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(settings_bp)

    # Register CLI commands
    from app.cli import register_cli
    register_cli(app)

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("errors/413.html"), 413

    return app
