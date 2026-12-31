# Adaptadores MCP

Camada reservada ao cliente MCP do cromo_term. Deve suportar descoberta de
ferramentas, validação de schemas, chamadas, timeouts, reconexão e identificação
da origem (`mcp:<server-id>`). Nenhuma conexão remota é ativada nesta etapa;
será adicionada após o servidor CROMOS_MCP ter autenticação e transporte seguro.
