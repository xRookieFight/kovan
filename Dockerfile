FROM docker.io/library/debian:bookworm-slim AS compiler
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev curl ca-certificates libstdc++6 && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY scripts/bootstrap.sh scripts/bootstrap.sh
RUN bash scripts/bootstrap.sh /opt/iyi
COPY iyi.mod .
COPY src src
RUN /opt/iyi/bin/iyi build --release src/main.iyi -o /usr/local/bin/kovan

FROM docker.io/library/debian:bookworm-slim
LABEL org.opencontainers.image.source="https://github.com/xRookieFight/kovan"
COPY --from=compiler /usr/local/bin/kovan /usr/local/bin/kovan
COPY --from=compiler /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
ENV KOVAN_BIND=0.0.0.0 KOVAN_DIRECTORY=/data
EXPOSE 6379
VOLUME ["/data"]
HEALTHCHECK --interval=10s --timeout=5s --retries=3 CMD ["kovan", "ping"]
ENTRYPOINT ["kovan"]
