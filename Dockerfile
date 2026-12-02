FROM registry.access.redhat.com/ubi10/ubi-minimal:10.3-1796161733@sha256:aebb7daff686a9f738ef94f0727a933de3280ecece334b0c235bbeffe8824332

COPY --from=ghcr.io/jdx/mise:2026.11.16@sha256:73f5e8ef98aa76ca8442309cbb301100372d9f187c3643a737138ca8601dfacf /usr/local/bin/mise /usr/local/bin/mise

USER 0

# ubi-minimal has no home directory or writable workspace for the unprivileged user.
# mise keeps its tools (including Python) under HOME. Group 0 gets the owner's permissions
# so the image also runs under an arbitrary uid.
ENV HOME=/home/itbench

RUN mkdir -p /home/itbench /itbench && \
    chown 1001:0 /home/itbench /itbench && \
    chmod g=u /home/itbench /itbench

USER 1001

WORKDIR /itbench

# Install the pinned tools (python, uv, helm) with mise.
# mise.minimal.toml leaves out the development-only tools
COPY mise.minimal.toml mise.toml
COPY mise.minimal.lock mise.lock

RUN mise trust && \
    mise install

# Install Python dependencies using uv lockfile
COPY pyproject.toml pyproject.toml
COPY uv.lock uv.lock

COPY requirements.yaml requirements.yaml

RUN mise exec -- uv sync --frozen --no-dev --no-install-project

# Copy project source and scenario data
COPY src/ src/
COPY inventory/ inventory/
COPY project/ project/
COPY scenarios/ scenarios/
COPY library/ library/

COPY README.md README.md

# Install itbench package into environment
RUN mise exec -- uv sync --frozen --no-dev

# Activate virtual environment in PATH
ENV PATH="/itbench/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1

# Install Ansible collections from requirements.yaml
RUN ansible-galaxy collection install -r requirements.yaml --no-cache

# Run through mise so `mise` and the pinned helm are on PATH for Ansible
ENTRYPOINT ["mise", "exec", "--", "itbench"]
CMD ["--help"]
