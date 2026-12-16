#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <string>
#include <vector>

// Inclua aqui os headers do seu núcleo que quiser expor. ex: #include "database.hpp"

#include "database.hpp"
#include "memoria.hpp"
#include "mensagens.hpp"
#include "sessoes_config.hpp"
#include "env_loader.hpp"

namespace {
    bool iniciar_core() {
        localizarECarregarDotEnv();
        const char* db_url= std::getenv("DATABASE_URL");
        return (db_url != nullptr && *db_url != '\0');
    }
}


PYBIND11_MODULE(cromos_core, m) {
    m.doc() = "Módulo nativo C++ cromos_core";
    m.def(
        "verificar_ambiente_db",
        &iniciar_core,
        "Carrega o .env e verifica se DATABASE_URL esta configurada"
    );

    // Exemplo de como expor metodos das classes:
    // py::class_<SessoesConfigRepository>(m, "SessoesConfigRepository")
    //     .def(py::init<Database&>(), py::keep_alive<1, 2>())
    //     .def("listar_sessoes", &SessoesConfigRepository::listarSessoes,
    //          py::arg("usuario_id") = std::nullopt, py::arg("limite") = 20);
}