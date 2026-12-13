FROM postgres:16-alpine

# Scripts in this directory run once, on first initialization of an empty data volume
COPY init/ /docker-entrypoint-initdb.d/

EXPOSE 5432
