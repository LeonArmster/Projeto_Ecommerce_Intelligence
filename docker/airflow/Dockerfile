FROM apache/airflow:3.1.3-python3.12

# Dependências do pipeline
COPY docker/airflow/requirements.txt /requirements.txt

# Ambiente Python isolado
RUN python -m venv /opt/airflow/pipeline-venv

# Instalação das dependências no ambiente do pipeline
RUN /opt/airflow/pipeline-venv/bin/python -m pip install \
    --no-cache-dir \
    -r /requirements.txt

# Validação das dependências durante o build
RUN /opt/airflow/pipeline-venv/bin/python -m pip check
