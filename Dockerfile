FROM ubuntu:22.04

# Install Python and dependencies
RUN apt-get update && apt-get install -y python3 python3-pip
RUN pip install flask flask-sqlalchemy

# Copy your app files
COPY app.py /app/
COPY templates/ /app/templates/

WORKDIR /app

# Expose port 5000
EXPOSE 5000

# Run Flask
CMD ["python3", "app.py"]