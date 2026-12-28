FROM eclipse-temurin:21-jre-jammy@sha256:a1f290685211bdddc1bae17d9de360807e6e2c21db84111d9420416786905e9c
WORKDIR /app
RUN mkdir -p .runtime/raw .runtime/knowledge && chown -R 10001:10001 .runtime
COPY backend.jar /app/backend.jar
USER 10001:10001
ENTRYPOINT ["java", "-jar", "/app/backend.jar"]
