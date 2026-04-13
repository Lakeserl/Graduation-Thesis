# =============================
# Some utility shortcuts
# =============================

# Temporarily mark current pointer as head
stamp:
	alembic stamp head

# Update changes
# pull main in advance
# mingw32-make update msg="..."
update:
	alembic upgrade head
	alembic revision --autogenerate -m "$(msg)"

# Update latest pointer
upg:
	alembic upgrade head

# Rollback 1 version
downg:
	alembic downgrade -1

# See DB's current version
current:
	alembic current

# See migration history
history:
	alembic history --verbose

merge:
	alembic merge heads -m "$(msg)"

# pip install granian[reload]
# to start server run:
# mingw32-make dev
dev:
	granian --interface asgi main:app \
		--host 0.0.0.0 \
		--port 8000 \
		--reload \
		--reload-paths . \
		--reload-ignore-dirs .venv \
		--log-level debug \
		--access-log
