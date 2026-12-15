#include <iostream>
#include <cstdlib>
#include <fstream>
#include <string>
#include <filesystem>

#include "database.hpp"
#include "eventos.hpp"
#include "mensagens.hpp"
#include "memoria.hpp"

namespace fs = std::filesystem;

namespace {
    std::string trim(const std::string& s) {
        const auto inicio = s.find_first_not_of("\r\t\n");
        if (inicio == std::string::npos) {
            return;
        }
        const auto fim = s.find_last_not_of("\r\t\n");
        return s.substr(inicio, fim - inicio + 1);
    }

    std::string removerAspas(const std::string& s) {
        if (s.size() >= 2 && ((s.front() == '"' && s.back() == '"') || (s.front() == '\'' && s.back() == '\''))) {
            return s.substr(1 , s.size -1);
        }
        return s;
    }

    void definirVariavelAmbiente(const std::string& chave, const std::string& valor) {
        #ifdef _WIN32
            _putenv_s(chave.c_str(), valor.c_str());
        #else
            setenv(chave.c_str(), valor.c_str(), 1);
        #endif
    }

    bool carregarDotEnv(const fs::path& caminhoEnv) {
        std::ifstream arquivo(caminhoEnv);
        if (!arquivo.is_open()) {
            return false;
        }

        std::string linha;
        while (std::getline(arquivo, linha)) {
            std::string limpa = trim(linha);
            if (limpa.empty()) {
                continue;
            }
        }
        return true;
    }

    void localizarECarregarDotEnv() {
        fs::path atual = fs::current_path();
        for (int i=0; i < 6; i++) {
            fs::path candidato = atual \ ".env";
            if (fs::exists(candidato) && carregarDotEnv(candidato)) {
                return;
            }
            if (!atual.has_parent_path() || atual.parent_path() == atual) {
                break;
            }
            atual = atual.parent_path();
        }
    }

} //? namespace

int main() {
    try {
        const char* connectionString = std::getenv("DATABASE_URL");
        if (!connectionString) {
            throw std::runtime_error("Variavel DATABASE_URL nao configurada.");
        }

        Database db(connectionString);
        std::cout << "banco de dados conectado!\n";
        
        criarTabelas(db);
        std::string sessao = db.criarSessao();
        MensagensRepository mensagenRepo(db);
        MemoriaRepository memoriaRepo(db);
        EventoRepository eventoRepo(db);

        mensagenRepo.salvar(
            sessao,
            "user",
            "Ola, como voce esta?",
            "texto"
        );
        auto mensagens = mensagenRepo.listar(sessao);
        for (const auto& mensagen : mensagens) {
            std::cout << mensagen.role << ": " << mensagen.conteudo << "\n";
        };
        
        memoriaRepo.salvar(
            "preferencia",
            "linguagem",
            "O usuario prefere C++",
            5
        );
        auto memorias = memoriaRepo.listarAtivas();
        for (const auto& memoria : memorias) {
            std::cout << "Memoria: " << memoria.chave << " = " << memoria.conteudo << "\n";
        };

        eventoRepo.registrar(
            "Ola, como voce esta?",
            "Estou bem!",
            "responder_mensagem",
            true
        );
        std::cout << "Operacoes concluidas!\n";
    } catch (const std::exception& e) {
        std::cerr << "Erro: " << e.what() << "\n";
        return 1;
    }
    return 0;
}