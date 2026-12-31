#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <cstdlib>
#include <optional>
#include <string>
#include <vector>

#include "acoes.hpp"
#include "database.hpp"
#include "env_loader.hpp"
#include "eventos.hpp"
#include "memoria.hpp"
#include "mensagens.hpp"
#include "sessoes_config.hpp"
#include "status_cromo_term_core.hpp"

namespace py = pybind11;

namespace {

bool iniciar_core() {
    cromo_term::env::localizarECarregarDotEnv();
    const char* db_url = std::getenv("DATABASE_URL");
    return (db_url != nullptr && *db_url != '\0');
}

} // namespace

PYBIND11_MODULE(cromo_term_core, m) {
    m.doc() = "Modulo nativo C++ cromo_term_core";

    m.def(
        "verificar_ambiente_db",
        &iniciar_core,
        "Carrega o .env e verifica se DATABASE_URL esta configurada"
    );

    m.def(
        "criar_tabelas",
        &criarTabelas,
        py::arg("db"),
        "Cria as tabelas do schema caso ainda nao existam"
    );

    py::class_<Database>(m, "Database")
        .def(py::init<>(), "Conecta usando DATABASE_URL resolvida pelo C++")
        .def(py::init<const std::string&>(), py::arg("conn_string"))
        .def("is_connected", &Database::isConnected)
        .def("criar_sessao", &Database::criarSessao);

    
    py::class_<AcaoDefinicao>(m, "AcaoDefinicao")
        .def(py::init<>())
        .def_readwrite("id", &AcaoDefinicao::id)
        .def_readwrite("gatilho", &AcaoDefinicao::gatilho)
        .def_readwrite("tipo_acao", &AcaoDefinicao::tipo_acao)
        .def_readwrite("alvo", &AcaoDefinicao::alvo)
        .def_readwrite("requer_confirmacao", &AcaoDefinicao::requer_confirmacao)
        .def_readwrite("permitido_user", &AcaoDefinicao::permitido_user)
        .def_readwrite("palavras_chave", &AcaoDefinicao::palavras_chave)
        .def_readwrite("descricao", &AcaoDefinicao::descricao)
        .def_readwrite("categoria", &AcaoDefinicao::categoria)
        .def_readwrite("plataforma", &AcaoDefinicao::plataforma)
        .def_readwrite("parametros", &AcaoDefinicao::parametros);

    py::class_<AcaoMatch>(m, "AcaoMatch")
        .def(py::init<>())
        .def_readwrite("acao", &AcaoMatch::acao)
        .def_readwrite("score", &AcaoMatch::score)
        .def_readwrite("permitida_para_role", &AcaoMatch::permitida_para_role);


    py::class_<AcoesEngine>(m, "AcoesEngine")
        .def(py::init<Database&>(), py::arg("database"), py::keep_alive<1, 2>())
        .def(
            "cadastrar_acao",
            &AcoesEngine::cadastrarAcao,
            py::arg("gatilho"),
            py::arg("tipo_acao"),
            py::arg("alvo"),
            py::arg("requer_confirmacao") = false,
            py::arg("permitido_user") = true
        )
        .def("listar_ativas", &AcoesEngine::listarAtivas)
        .def(
            "resolver_acao",
            &AcoesEngine::resolverAcao,
            py::arg("entrada_usuario"),
            py::arg("role_usuario") = "user",
            py::arg("limiar_minimo") = 0.60
        )        
        .def(
            "retornar_registros_especificos",
            &AcoesEngine::retornarRegistrosEspecificos,
            py::arg("plataforma") = "",
            py::arg("categoria") = "",
            py::arg("termo") = "",
            py::arg("role_usuario") = "user",
            py::arg("limite") = 10
        );

        

    py::class_<EventoRepository>(m, "EventoRepository")
        .def(py::init<Database&>(), py::arg("database"), py::keep_alive<1, 2>())
        .def(
            "registrar",
            &EventoRepository::registrar,
            py::arg("entrada"),
            py::arg("resposta"),
            py::arg("acao"),
            py::arg("sucesso"),
            py::arg("sessao_id") = py::none(),
            py::arg("ferramenta") = py::none(),
            py::arg("argumentos_json") = py::none(),
            py::arg("resultado_json") = py::none()
        )
        .def(
            "adicionar_feedback",
            &EventoRepository::adicionarFeedback,
            py::arg("id"),
            py::arg("feedback")
        )
        .def(
            "registrar_completo",
            &EventoRepository::registrar_completo,
            py::arg("entrada"),
            py::arg("resposta"),
            py::arg("acao"),
            py::arg("sucesso"),
            py::arg("ferramenta") = "",
            py::arg("argumentos_json") = "{}",
            py::arg("resultado_json") = "{}"
        );

    py::class_<Memoria>(m, "Memoria")
        .def(py::init<>())
        .def_readwrite("id", &Memoria::id)
        .def_readwrite("tipo", &Memoria::tipo)
        .def_readwrite("chave", &Memoria::chave)
        .def_readwrite("conteudo", &Memoria::conteudo)
        .def_readwrite("importancia", &Memoria::importancia)
        .def_readwrite("ativo", &Memoria::ativo);

    py::class_<MemoriaRepository>(m, "MemoriaRepository")
        .def(py::init<Database&>(), py::arg("database"), py::keep_alive<1, 2>())
        .def(
            "salvar",
            &MemoriaRepository::salvar,
            py::arg("tipo"),
            py::arg("chave"),
            py::arg("conteudo"),
            py::arg("importancia") = 3
        )
        .def("listar_ativas", &MemoriaRepository::listarAtivas)
        .def("desativar", &MemoriaRepository::desativar, py::arg("id"));

    py::class_<Mensagem>(m, "Mensagem")
        .def(py::init<>())
        .def_readwrite("id", &Mensagem::id)
        .def_readwrite("sessao_id", &Mensagem::sessao_id)
        .def_readwrite("role", &Mensagem::role)
        .def_readwrite("conteudo", &Mensagem::conteudo)
        .def_readwrite("origem", &Mensagem::origem);

    py::class_<MensagensRepository>(m, "MensagensRepository")
        .def(py::init<Database&>(), py::arg("database"), py::keep_alive<1, 2>())
        .def(
            "salvar",
            &MensagensRepository::salvar,
            py::arg("sessao_id"),
            py::arg("role"),
            py::arg("conteudo"),
            py::arg("origem") = "texto"
        )
        .def("listar", &MensagensRepository::listar, py::arg("sessao_id"));

    py::class_<SessaoInfo>(m, "SessaoInfo")
        .def(py::init<>())
        .def_readwrite("id", &SessaoInfo::id)
        .def_readwrite("usuario_id", &SessaoInfo::usuario_id)
        .def_readwrite("titulo", &SessaoInfo::titulo)
        .def_readwrite("atualizado_em", &SessaoInfo::atualizado_em);

    py::class_<ConfigUsuario>(m, "ConfigUsuario")
        .def(py::init<>())
        .def_readwrite("usuario_id", &ConfigUsuario::usuario_id)
        .def_readwrite("tema_tui", &ConfigUsuario::tema_tui)
        .def_readwrite("aprender_automatico", &ConfigUsuario::aprender_automatico)
        .def_readwrite("confirmar_acoes", &ConfigUsuario::confirmar_acoes)
        .def_readwrite("sessao_padrao_id", &ConfigUsuario::sessao_padrao_id);

    py::class_<SessoesConfigRepository>(m, "SessoesConfigRepository")
        .def(py::init<Database&>(), py::arg("database"), py::keep_alive<1, 2>())
        .def(
            "criar_sessao",
            &SessoesConfigRepository::criarSessao,
            py::arg("titulo"),
            py::arg("usuario_id") = std::nullopt
        )
        .def(
            "listar_sessoes",
            &SessoesConfigRepository::listarSessoes,
            py::arg("usuario_id") = std::nullopt,
            py::arg("limite") = 20
        )
        .def("tocar_sessao", &SessoesConfigRepository::tocarSessao, py::arg("sessao_id"))
        .def(
            "obter_config_usuario",
            &SessoesConfigRepository::obterConfigUsuario,
            py::arg("usuario_id")
        )
        .def(
            "salvar_config_usuario",
            &SessoesConfigRepository::salvarConfigUsuario,
            py::arg("cfg")
        )
        .def(
            "obter_config_sistema",
            &SessoesConfigRepository::obterConfigSistema,
            py::arg("chave"),
            py::arg("padrao") = ""
        )
        .def(
            "definir_config_sistema",
            &SessoesConfigRepository::definirConfigSistema,
            py::arg("chave"),
            py::arg("valor"),
            py::arg("ator_role") = "user"
        );


    auto status_compat = [](py::object db) -> std::string {
        if (db.is_none()) {
            try {
                Database conn;
                return cromo_term::status_db(conn);
            } catch (const std::exception& e) {
                return std::string("offline (") + e.what() + ")";
            }
        }
        return cromo_term::status_db(db.cast<Database&>());
    };

    //? Alias opcional durante a transição para nao quebrar chamadas antigas
    m.def(
        "status_core",
        status_compat,
        py::arg("db") = py::none(),
        "Alias de compatibilidade para status()"
    );

    m.def(
        "status",
        status_compat,
        py::arg("db") = py::none(),
        "Retorna o status do modulo cromo_term_core e da conexao PostgreSQL"
    );


    m.def("status_db", [](Database& db) {
        return cromo_term::status_db(db);
    });

}