import os
os.add_dll_directory(r"C:\msys64\ucrt64\bin")

from cromos_alfa.nlp.chat import chat_process
from cromos_alfa.nlp import estado

frase = "pesquisa gatos & cães #1 no youtube"

print("ENTRADA:", repr(frase))
print("CARACTERES:", [hex(ord(c)) for c in frase])

resp = chat_process(frase)

print("AGENTE:", estado.ultimo_turno_usou_agente)
print("RESPOSTA:", resp)