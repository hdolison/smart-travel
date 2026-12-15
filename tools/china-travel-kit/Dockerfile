FROM python:3.12-slim
WORKDIR /app
COPY . /app
EXPOSE 8765
CMD ["python", "-m", "china_travel_kit", "serve", "--host", "0.0.0.0", "--port", "8765"]
