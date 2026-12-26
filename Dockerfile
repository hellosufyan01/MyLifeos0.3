FROM python:3.13-slim
WORKDIR /srv
RUN useradd --create-home mylife && chown mylife /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "gunicorn>=23,<24"
COPY *.py ./
COPY static static
COPY templates templates
USER mylife
ENV PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8000} --workers ${MYLIFE_WORKERS:-2} --threads 4 wsgi:application"]
