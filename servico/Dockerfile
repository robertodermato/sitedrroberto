FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY perfis.json .
COPY avaliacoes ./avaliacoes
COPY simulado ./simulado

# Usuário sem privilégio, dono só das duas pastas em que o serviço grava.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin avaliacoes \
    && mkdir /dados /saida \
    && chown avaliacoes:avaliacoes /dados /saida
USER 10001

# Aprovado enquanto a última execução boa tiver menos de 26 horas.
HEALTHCHECK --interval=5m --timeout=15s --start-period=5m --retries=2 \
    CMD ["python", "-m", "avaliacoes", "saude"]

CMD ["python", "-m", "avaliacoes", "rodar"]
