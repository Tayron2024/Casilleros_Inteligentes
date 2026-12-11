FROM eclipse-mosquitto:2

USER root

COPY mosquitto.conf /mosquitto/config/mosquitto.conf
COPY init.sh /usr/local/bin/init-mosquitto.sh

RUN chmod +x /usr/local/bin/init-mosquitto.sh \
    && mkdir -p /mosquitto/data /mosquitto/log \
    && chown -R mosquitto:mosquitto /mosquitto

ENTRYPOINT ["/usr/local/bin/init-mosquitto.sh"]
