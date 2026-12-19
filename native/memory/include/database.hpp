#pragma once

#include <pqxx/pqxx>
#include <memory>
#include <string>


class Database {
    private:
        std::unique_ptr<pqxx::connection> conn;
    
    public:
        Database(); //? Carrega o .env via env_loader.hpp
        explicit Database(const std::string& connString);
        pqxx::connection& getConnection();
        bool isConnected() const;
        std::string criarSessao();
};

void criarTabelas(Database& db);