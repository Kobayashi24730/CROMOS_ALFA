#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <string>

namespace py = pybind11;

static py::dict status_cromos_py(Database* db = nullptr) {
    py::dict info;
    info["module"] = "cromos_core";
    info["backend"] = "cmake_lipqxx";

    localizarECarregarDotEnv();
    const char* db_url = std::getenv("DATABASE_URL");
    info["ambiente_ok"] = (db_url != nullptr && *db_url != '\0');

    if (db == nullptr) {
        info["conectado"] = false;
        info["status"] = "sem_conexao";
        return info;
    }

    bool conectado = false;
    try {
        conectado = db->isConnected();
    } catch (...) {
        conectado = false;
    }

    info["conectado"] = conectado;
    info["status"] = conectado ? "online" : "desconectado";

    if (conectado) {
        try {
            pqxx::nontransaction txn(db->getConnection());
            auto row = txn.exec("SELECT current_database(), current_user, version()").one_row();
            info["database"] = row[0].as<std::string>();
            info["usuario"] = row[1].as<std::string>();
            info["versao_pg"] = row[2].as<std::string>();
        } catch (const std::exception& e) {
            info["status"] = "erro_consulta";
            info["erro"] = e.what();
        }
    }

    return info;    
}