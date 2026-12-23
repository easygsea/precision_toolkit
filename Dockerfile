# Environment variables
ARG BEDOPS_VERSION=2.4.41
ARG BEDTOOLS_VERSION=2.31.0
ARG D2_VERSION=0.7.0
ARG DOTNET_CHANNEL=10.0
ARG HAPPY_VERSION=0.3.15
ARG HTSLIB_VERSION=1.21
ARG JOBLIB_VERSION=0.14.1
ARG MAFFT_VERSION=7.505-1
ARG PSUTIL_VERSION=6.1.1
ARG PYTHON_VERSION=3.13.12
ARG TRUVARI_VERSION=5.4.0
ARG UV_VERSION=0.13.5
ARG WITTYER_DOTNET=net6.0
ARG WITTYER_VERSION=0.5.2

# Stage 1: Build witty.er from source
FROM mcr.microsoft.com/dotnet/sdk:${DOTNET_CHANNEL} AS witty_er_builder
ARG WITTYER_DOTNET
ARG WITTYER_VERSION
WORKDIR /opt/witty.er

# Build witty.er as-is for its own target framework (net6.0); the .NET 10 SDK builds older targets unchanged.
# It runs on the .NET 10 runtime via DOTNET_ROLL_FORWARD=Major (set in the witty.er wrapper only).
# Note: DOTNET_CHANNEL is used instead of DOTNET_VERSION because Microsoft's .NET images set
# ENV DOTNET_VERSION to the full patch version (e.g. 10.0.14), which would override an ARG of the same name.
RUN apt-get update && apt-get install -y --no-install-recommends git && \
    rm -rf /var/lib/apt/lists/* && \
    git clone https://github.com/Illumina/witty.er.git . && \
    git checkout tags/v${WITTYER_VERSION} -b v${WITTYER_VERSION}-build && \
    cd Wittyer && \
    dotnet publish . -c Release && \
    test -f "bin/Release/${WITTYER_DOTNET}/Wittyer.dll"

# Stage 2: .NET runtime
FROM mcr.microsoft.com/dotnet/runtime:${DOTNET_CHANNEL} AS dotnet_runtime

# Stage 3: uv binary
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv_binary

# Stage 4: hap.py quantify with indel size bins 1-5, 6-15, 16-25, 26-50 and 51+ bp
FROM mgibio/hap.py:v${HAPPY_VERSION} AS happy_builder
ARG HAPPY_VERSION
WORKDIR /opt/hap.py-source
COPY src/happy_indel_bins.py /tmp/
RUN git clone --depth 1 --branch "v${HAPPY_VERSION}" https://github.com/Illumina/hap.py.git . && \
    python3 /tmp/happy_indel_bins.py && \
    mkdir build && cd build && \
    cmake .. -DCMAKE_BUILD_TYPE=Release -DBUILD_VCFEVAL=OFF && \
    make -j "$(nproc)" quantify

# Stage 5: Final runtime
FROM mgibio/hap.py:v${HAPPY_VERSION}
ARG BEDOPS_VERSION
ARG BEDTOOLS_VERSION
ARG D2_VERSION
ARG HTSLIB_VERSION
ARG JOBLIB_VERSION
ARG MAFFT_VERSION
ARG PSUTIL_VERSION
ARG PYTHON_VERSION
ARG TRUVARI_VERSION
ARG WITTYER_DOTNET
ARG WITTYER_VERSION
WORKDIR /app

# Update system libraries and build tools, upgrade python2.7 libraries, and uninstall vulnerable packages
RUN apt-get update && apt-get upgrade -y && \
    apt-get install -y --no-install-recommends software-properties-common && \
    add-apt-repository ppa:ubuntu-toolchain-r/test && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
    gawk \
    apt-transport-https \
    build-essential \
    gcc-10 \
    g++-10 \
    curl \
    libbz2-dev \
    libdb5.3-dev \
    libexpat1-dev \
    libffi-dev \
    libgdbm-dev \
    liblzma-dev \
    libncurses5-dev \
    libncursesw5-dev \
    libreadline-dev \
    libsqlite3-dev \
    libssl-dev \
    software-properties-common \
    unzip \
    wget \
    zlib1g-dev && \
    update-alternatives --install /usr/bin/gcc gcc /usr/bin/gcc-10 100 --slave /usr/bin/g++ g++ /usr/bin/g++-10 && \
    # Python 2.7 packages upgrade, rebuild, and remove vulnerable packages
    pip install --upgrade --no-cache-dir "joblib==${JOBLIB_VERSION}" "psutil==${PSUTIL_VERSION}" && \
    pip uninstall -y bx-python && \
    pip install --no-cache-dir bx-python --no-binary bx-python && \
    pip uninstall -y cryptography cvxopt idna lxml numexpr pillow pip py pyxdg pycrypto setuptools && \
    # Install mafft (dependency for truvari)
    wget --quiet "https://mafft.cbrc.jp/alignment/software/mafft_${MAFFT_VERSION}_amd64.deb" && \
    dpkg -i "mafft_${MAFFT_VERSION}_amd64.deb" && \
    rm "mafft_${MAFFT_VERSION}_amd64.deb" && \
    # Build htslib (dependency for bcftools and samtools)
    wget --quiet "https://github.com/samtools/htslib/releases/download/${HTSLIB_VERSION}/htslib-${HTSLIB_VERSION}.tar.bz2" && \
    tar -xjf "htslib-${HTSLIB_VERSION}.tar.bz2" && \
    cd "htslib-${HTSLIB_VERSION}" && \
    ./configure --prefix=/opt/hap.py && \
    make && make install && \
    # Build bcftools
    cd .. && \
    wget --quiet "https://github.com/samtools/bcftools/releases/download/${HTSLIB_VERSION}/bcftools-${HTSLIB_VERSION}.tar.bz2" && \
    tar -xjf "bcftools-${HTSLIB_VERSION}.tar.bz2" && \
    cd "bcftools-${HTSLIB_VERSION}" && \
    ./configure --prefix=/opt/hap.py && \
    make && make install && \
    cd .. && \
    # Build samtools
    wget --quiet "https://github.com/samtools/samtools/releases/download/${HTSLIB_VERSION}/samtools-${HTSLIB_VERSION}.tar.bz2" && \
    tar -xjf "samtools-${HTSLIB_VERSION}.tar.bz2" && \
    cd "samtools-${HTSLIB_VERSION}" && \
    ./configure --prefix=/opt/hap.py && \
    make && make install && \
    cd .. && rm -rf htslib-* samtools-* bcftools-* && \
    # Install precompiled bedtools
    wget --quiet "https://github.com/arq5x/bedtools2/releases/download/v${BEDTOOLS_VERSION}/bedtools.static" && \
    chmod a+x bedtools.static && \
    mv bedtools.static /opt/hap.py/bin/bedtools && \
    # Install bedops
    wget --quiet "https://github.com/bedops/bedops/releases/download/v${BEDOPS_VERSION}/bedops_linux_x86_64-v${BEDOPS_VERSION}.tar.bz2" && \
    mkdir "bedops_linux_x86_64-v${BEDOPS_VERSION}" && \
    tar -jxf "bedops_linux_x86_64-v${BEDOPS_VERSION}.tar.bz2" -C "bedops_linux_x86_64-v${BEDOPS_VERSION}" && \
    cp bedops_linux_x86_64-v"${BEDOPS_VERSION}"/bin/* /opt/hap.py/bin/ && \
    rm -rf bedops_linux_x86_64-v"${BEDOPS_VERSION}"* && \
    # Install d2
    wget --quiet "https://github.com/terrastruct/d2/releases/download/v${D2_VERSION}/d2-v${D2_VERSION}-linux-amd64.tar.gz" && \
    tar -xzf "d2-v${D2_VERSION}-linux-amd64.tar.gz" && \
    mv "d2-v${D2_VERSION}/bin/d2" /opt/hap.py/bin/d2 && \
    rm -rf "d2-v${D2_VERSION}"* && \
    # Build Python
    wget --quiet "https://www.python.org/ftp/python/${PYTHON_VERSION}/Python-${PYTHON_VERSION}.tgz" && \
    tar -xzf "Python-${PYTHON_VERSION}.tgz" && \
    cd "Python-${PYTHON_VERSION}" && \
    ./configure --enable-optimizations && \
    make -j "$(nproc)" && \
    make install && cd .. && rm -rf "Python-${PYTHON_VERSION}" "Python-${PYTHON_VERSION}.tgz" && \
    python3 -m pip wheel pysam==0.24.1 --no-binary pysam -w /wheels/ && \
    apt-get remove --purge -y wget apt-transport-https software-properties-common build-essential && \
    apt-get autoremove -y && apt-get clean && rm -rf /var/lib/apt/lists/*

# Install .NET runtime
COPY --from=dotnet_runtime /usr/share/dotnet /usr/share/dotnet
RUN ln -sf /usr/share/dotnet/dotnet /usr/bin/dotnet
ENV DOTNET_ROOT=/usr/share/dotnet \
    DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 \
    DOTNET_CLI_TELEMETRY_OPTOUT=1

# Copy hap.py quantify with the extra indel size bins
COPY --from=happy_builder /opt/hap.py-source/build/bin/quantify /opt/hap.py/bin/quantify

# Copy witty.er binary
COPY --from=witty_er_builder /opt/witty.er/Wittyer/bin/Release/${WITTYER_DOTNET} /witty.er/lib

# Set environment variables
ENV PATH="$PATH:/opt/hap.py/bin:/opt/truvari/bin:/witty.er/bin:/opt/hap.py/libexec/rtg-tools-install"
ENV PATH="$PATH:/usr/bin"

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Update shebangs, create wrapper script, smoke-test witty.er, set python defaults, and install truvari
RUN find /opt/hap.py/bin -type f -name "*.py" -exec sed -i 's~#!/usr/bin/python~#!/usr/bin/env python2.7~' {} \; && \
    # Wrapper: DOTNET_ROLL_FORWARD=Major lets witty.er (built for net6.0) run on the .NET 10 runtime
    mkdir -p /witty.er/bin && \
    printf '#!/bin/bash\nexport DOTNET_ROLL_FORWARD=Major\nexec dotnet /witty.er/lib/Wittyer.dll "$@"\n' > /witty.er/bin/witty.er && \
    chmod +x /witty.er/bin/witty.er && \
    dotnet --info && \
    # Smoke-test the actual wrapper: fail on missing DLL, missing framework, or an unhandled exception
    { WITTYER_OUT="$(witty.er --version 2>&1)" || { echo "${WITTYER_OUT}"; echo "witty.er --version exited non-zero" >&2; exit 1; }; } && \
    echo "${WITTYER_OUT}" && \
    echo "${WITTYER_OUT}" | grep -q "^witty\.er ${WITTYER_VERSION}" && \
    update-alternatives --install /usr/bin/python python /usr/local/bin/python3 1 && \
    update-alternatives --install /usr/bin/pip pip /usr/local/bin/pip3 1 && \
    python -m pip install --no-cache-dir --upgrade pip setuptools && \
    python -m venv /opt/truvari && \
    /opt/truvari/bin/pip install --no-cache-dir --upgrade pip && \
    /opt/truvari/bin/pip install --no-cache-dir "truvari==${TRUVARI_VERSION}"

# CDI-158 fix som.py inconsistency issue
RUN sed -i 's~True,  # pass_only~not args.inc_nonpass, # account for nonpass in truth vcf~' /opt/hap.py/bin/som.py

# Install project dependencies
COPY --from=uv_binary /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT="/usr/local/"
COPY pyproject.toml uv.lock /app/

RUN pip install --no-cache-dir /wheels/pysam*.whl && \
    uv sync --no-install-project && \
    rm -rf /wheels /tmp/* /root/.cache

# Install project source (This is removed in the CI pipeline)
COPY src/ /app/src/
COPY README.md /app/

RUN uv build --wheel --out-dir dist/ && \
    pip install --no-cache-dir --no-deps dist/*.whl && \
    rm -rf dist/ /root/.cache
