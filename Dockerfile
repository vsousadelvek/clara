# 1. Usar uma imagem base oficial do Python
# Usamos a versão slim por ser mais leve, ideal para produção
FROM python:3.11-slim

# 2. Definir o diretório de trabalho dentro do contêiner
# Todos os comandos a seguir serão executados a partir deste diretório
WORKDIR /code

# 3. Copiar o arquivo de dependências primeiro
# Isso aproveita o cache do Docker. Se o requirements.txt não mudar,
# o Docker não reinstala as dependências a cada build.
COPY requirements.txt .

# 4. Instalar as dependências
RUN pip install --no-cache-dir --upgrade -r requirements.txt

# para dentro do diretório de trabalho do contêiner
COPY ./app /code/app

# 6. Expor a porta que nossa aplicação usa aawe
# O FastAPI com Uvicorn, por padrão, roda na porta 8000
EXPOSE 8000

# 7. Definir o comando para iniciar a aplicação
# Este comando será executado quando o contêiner iniciar
# Usamos gunicorn como um worker manager para uvicorn, uma prática recomendada para produção
CMD ["gunicorn", "-w", "4", "-k", "uvicorn.workers.UvicornWorker", "app.main:app", "--bind", "0.0.0.0:8000"]