# The production web server: dashboard files, HTTPS, and the way to the API.
FROM nginxinc/nginx-unprivileged:1.30-trixie
USER root
RUN rm -rf /usr/share/nginx/html/* /docker-entrypoint.d/* && mkdir /tls && chown nginx /tls
COPY services/web/nginx.conf /etc/nginx/nginx.conf
COPY --chmod=755 services/web/certificate.sh /docker-entrypoint.d/certificate.sh
COPY web /usr/share/nginx/html
USER nginx
EXPOSE 8443
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s CMD ["curl", "-fsk", "--noproxy", "*", "-o", "/dev/null", "https://127.0.0.1:8443/index.html"]
