#include <iostream>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <filesystem>

namespace fs = std::filesystem;

namespace {
    std::string trim(const std::string& s) {
        const auto inicio = s.find_first_not_of(" \t\r\n");
        if (inicio == std::string::npos) return "";
        const auto fim = s.find_last_not_of(" \t\r\n");
        return s.substr(inicio, fim - inicio + 1);
    }

    std::string removerAspas(const std::string& s) {
        if (s.size() >=2 && ((s.front() == '"' && s.back() == '"') || (s.front() == '\'' && s.back() == '\''))) {
            return s.substr(1, s.size() - 2);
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
            if (limpa.empty() || limpa[0] == '#') {
                continue;
            }
    
            if (limpa.rfind("export", 0) == 0 || limpa.rfind("export\t", 0) == 0) {
                limpa = trim(limpa.substr(6));
            }
    
            const auto posIgual = limpa.find("=");
            if (posIgual == std::string::npos) {
                continue;
            }
            
            std::string chave = trim(limpa.substr(0, posIgual));
            std::string valor = removerAspas(trim(limpa.substr(posIgual + 1)));
    
            if (chave.empty()) {
                continue;
            }
    
            //? So define se ainda não existir no ambiente.
            if(std::getenv(chave.c_str()) == nullptr) {
                definirVariavelAmbiente(chave, valor);
            }
    
        }
        return true;
    }
    
    
    void localizarECarregarDotEnv() {
        fs::path atual = fs::current_path();
        for (int i=0; i < 6; i++) {
            fs::path candidato = atual / ".env";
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