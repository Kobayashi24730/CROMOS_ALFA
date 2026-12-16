#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <cstdlib>
#include <optional>
#include <string>
#include <vector>

#include "acoes.hpp"
#include "database.hpp"
#include "memoria.hpp"
#include "mensagens.hpp"
#include "sessoes_config.hpp"
#include "env_loader.hpp"


// Inclua aqui os headers do nucleo que quiser expor. ex: #include "database.hpp"

namespace py = pybind11;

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

    py::class_<Database>(m, "Database")
        .def(py::init<const std::string&>, py::arg("connection_string"))
        .def_readwrite("isConnected", &Database::isConnected)
        .def_readwrite("criarSessao", &Database::criarSessao);

    m.def(
        "criar_tabelas",
        &criarTabelas,
        py::arg("db"),
        "Cria as tabelas do schema caso ainda nao existam"
    );


    // Expondo a Database
    py::class_<Database>(m, "Database")
        .def(py::init<const std::string&>(), py::arg("connection_string"));

    py::class_<AcaoDefinicao>(m, "AcaoDefinicao")
        .def(py::init<>())
        .def_readwrite("id", &AcaoDefinicao::id)
        .def_readwrite("gatilho", &AcaoDefinicao::gatilho)
        .def_readwrite("tipo_acao", &AcaoDefinicao::tipo_acao)
        .def_readwrite("alvo", &AcaoDefinicao::alvo)
        .def_readwrite("requer_confirmacao", &AcaoDefinicao::requer_confirmacao)
        .def_readwrite("permitido_user", &AcaoDefinicao::permitido_user);
    
    py::class_<AcaoMatch>(m, "AcaoMatch")
        .def(py::init<>())
        .def_readwrite("acao", &AcaoMatch::acao)
        .def_readwrite("score", &AcaoMatch::score)
        .def_readwrite("permitida", &AcaoMatch::permitida);

    py::class_<AcoesEngine>(m, "AcoesEngine")
        .def(py::init<Database>(), py::arg("database"), py::keep_alive<1, 2>())
        .def(
            "cadastrar_acao",
            &AcoesEngine::cadastrarAcao,
            py::arg("gatilho"),
            py::arg("tipo_acao"),
            py::arg("alvo"),
            py::arg("requer_confirmacao") = false,
            py::arg("permitido_user") = true
        )
        .def("listarAtivas", &AcoesEngine::listarAtivas)
        .def(
            "resolverAcao",
            &AcoesEngine::resolverAcao,
            py::arg("entrada_usuario")
            py::arg("role_usuario") = "user",
            py::arg("limiar_minimo") = 0.5
        );

    py::class_<EventoRepository>(m, "EventoRepository")
        .def(py::init<>())
        .def_readwrite("entrada", &EventoRepository::entrada)
        .def_readwrite("resposta", &EventoRepository::resposta)
        .def_readwrite("acao", &EventoRepository::acao)
        .def_readwrite("sucesso", &EventoRepository::sucesso)
        .def_readwrite("id", &EventoRepository::id)
        .def_readwrite("", &EventoRepository::feedback);

    py::class_<EventoRepository>(m, "EventoRepository")
        .def(py::init<EventoRepository>(), py::arg("database"), py::keep_alive<1,2>())
        .def(
            "registrar",
            &EventoRepository::registrar,
            py::arg("entrada"),
            py::arg("resposta"),
            py::arg("acao"),
            py::arg("sucesso");
        )
        .def(
            "adicionar_feedback",
            &EventoRepository::adicionarFeedback,
            py::arg("id"),
            py::arg("feedback");
        )

    // Outro exemplo de como expor metodos das classes:
    // py::class_<SessoesConfigRepository>(m, "SessoesConfigRepository")
    //     .def(py::init<Database&>(), py::keep_alive<1, 2>())
    //     .def("listar_sessoes", &SessoesConfigRepository::listarSessoes,
    //          py::arg("usuario_id") = std::nullopt, py::arg("limite") = 20);
}