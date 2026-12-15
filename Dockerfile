FROM debian:trixie-slim AS unpack
WORKDIR /out
COPY mediaflow.fpk /tmp/package.fpk
RUN tar xf /tmp/package.fpk app.tgz && tar xzf app.tgz && chmod +x bin/mediaflow bin/engine/bun && bin/mediaflow --gallery_dl --version && bin/mediaflow --yt_dlp --version
FROM debian:trixie-slim
COPY --from=unpack /out/bin/ /opt/mediaflow/
WORKDIR /data
ENV MF_DATA=/data MF_MEDIA=/downloads HOME=/data
EXPOSE 18086
ENTRYPOINT ["/opt/mediaflow/mediaflow"]
