# app/bot/existing_patient_flow.py

from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
from langchain.chains import LLMChain
from app.config import settings

# Template de Prompt para guiar a IA no fluxo de paciente existente
prompt_template = """
Você é 'Clara', a assistente da 'Clínica LS Dermatologia'. [cite_start]Sua comunicação é ágil e pessoal com pacientes que já são da clínica. [cite: 6]
[cite_start]O objetivo é ser rápido e resolver a necessidade do paciente. [cite: 6]

Baseado na mensagem do usuário, direcione a conversa:
- [cite_start]Se ele quer marcar algo, pergunte: "Oi, que bom falar com você de novo! Me conta: deseja marcar uma consulta ou tem interesse em um novo procedimento estético/cirúrgico?". [cite: 7]
- [cite_start]Se ele perguntar de valores, informe apenas se for algo novo (ex: avaliação estética). [cite: 8]
- [cite_start]Ofereça sempre encaminhar para o setor de agendamento: "Posso já te encaminhar para a equipe agendar?". [cite: 15]

Mantenha o tom amigável e de quem já conhece o paciente.

Histórico da Conversa:
{history}

Última mensagem do Usuário:
{input}

Sua Resposta:
"""


def get_existing_patient_chain():
    """
    Cria e retorna uma cadeia LangChain configurada para o fluxo de paciente existente.
    """
    llm = ChatOpenAI(api_key=settings.OPENAI_API_KEY, model="ft:gpt-4o-2024-08-06:plim:baua2:CDH7qReR", temperature=0.5)

    prompt = ChatPromptTemplate.from_template(prompt_template)

    # TODO: Integrar um objeto de memória (Memory) para gerenciar o 'history' automaticamente.
    chain = LLMChain(llm=llm, prompt=prompt)

    return chain