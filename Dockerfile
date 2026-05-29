FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN git init && git add -A && git config user.email "docker@local" && git config user.name "Docker" && git commit -m "Initial commit" && echo "db.sqlite3" >> .gitignore && echo "__pycache__/" >> .gitignore && git add .gitignore && git commit --amend --no-edit

RUN python manage.py migrate

EXPOSE 8000

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]