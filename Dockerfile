FROM python:3.11-slim
WORKDIR /trainer
ENV PYTHONPATH=/trainer/src PYTHONDONTWRITEBYTECODE=1
COPY . .
EXPOSE 8071
CMD ["python3", "-m", "horizonfeed", "--spool", "/queue/labels.sqlite", "serve", "--host", "0.0.0.0"]
