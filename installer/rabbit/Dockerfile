# RabbitMQ broker between the DaaS backend and the agents in the instances
# (see README.md). The DaaS backend starts it as daas-0-rabbit on its start
# (src/config/container.toml), bound to 172.17.0.1 (docker0).

# 3.13: the last 3.x release, the version this setup runs with. The -management image adds the
# management API, which the backend uses to give every container instance a login of its own
# (published on 127.0.0.1 of the host only, see src/config/container.toml).
FROM rabbitmq:3.13-management

COPY rabbitmq.conf /etc/rabbitmq/rabbitmq.conf
