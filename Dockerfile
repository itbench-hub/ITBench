FROM registry.access.redhat.com/ubi10/ubi-minimal:10.3-1797496997@sha256:e4afdd8e55559329964e4935c83bfe0dafe65dd3ece550c4e5f531127b6c31ae

COPY --from=ghcr.io/jdx/mise:2026.12.14@sha256:68ceb7211167d149314203a33d18f004085412d61b0187b2923b564b43586ea7 /usr/local/bin/mise /usr/local/bin/mise

USER 0

# ubi-minimal has no home directory or writable workspace for the unprivileged user.
# mise keeps its tools (including Python) under HOME. Group 0 gets the owner's permissions
# so the image also runs under an arbitrary uid.
ENV HOME=/home/itbench

RUN microdnf update -y && \
    microdnf install git -y

RUN mkdir -p /home/itbench /itbench && \
    chown 1001:0 /home/itbench /itbench && \
    chmod g=u /home/itbench /itbench

USER 1001

WORKDIR /itbench

# Install the pinned tools (python, uv, helm) with mise.
# mise.minimal.toml leaves out the development-only tools
COPY --chown=1001:0 components/runner/mise.toml mise.toml
COPY --chown=1001:0 components/runner/mise.lock mise.lock

RUN mise trust

COPY --chown=1001:0 components/runner/ansible.cfg ansible.cfg

# Install Python dependencies using uv lockfile
COPY --chown=1001:0 pyproject.toml pyproject.toml
COPY --chown=1001:0 uv.lock uv.lock

COPY --chown=1001:0 components/runner/requirements.yaml requirements.yaml

RUN mise exec -- uv sync --frozen --no-dev --no-install-project

# Copy project source and scenario data
COPY --chown=1001:0 src/ src/
COPY --chown=1001:0 inventory/ inventory/
COPY --chown=1001:0 project/ project/
COPY --chown=1001:0 scenarios/ scenarios/
COPY --chown=1001:0 library/ library/


COPY --chown=1001:0 README.md README.md

# Install itbench package into environment
RUN mise exec -- uv sync --frozen --no-dev

# Activate virtual environment in PATH
ENV PATH="/itbench/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1

# Install Ansible collections from requirements.yaml
RUN ansible-galaxy collection install -r requirements.yaml -p project/collections --no-cache

# Run through mise so `mise` and the pinned helm are on PATH for Ansible
ENTRYPOINT ["mise", "exec", "--", "itbench"]
CMD ["--help"]
