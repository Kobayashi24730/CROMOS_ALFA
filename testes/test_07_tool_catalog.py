import unittest
from cromo_term.execution.contracts import ToolCatalog, ToolSpec

class TestToolCatalog(unittest.TestCase):
    def test_registra_e_descreve_ferramenta_local(self):
        catalog = ToolCatalog()
        catalog.register(ToolSpec(
            name="system.ping", description="Verifica disponibilidade",
            input_schema={"type": "object", "properties": {}},
            handler=lambda args: {"ok": True}, source="local"
        ))
        self.assertEqual(catalog.get("system.ping").source, "local")
        self.assertEqual(catalog.describe()[0]["name"], "system.ping")

    def test_rejeita_colisao_de_nome(self):
        catalog = ToolCatalog()
        spec = ToolSpec("files.read", "Leitura", {"type": "object"}, lambda args: None)
        catalog.register(spec)
        with self.assertRaises(ValueError):
            catalog.register(spec)

if __name__ == "__main__":
    unittest.main()
