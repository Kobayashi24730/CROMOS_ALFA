#include "acoes.hpp"
#include <algorithm>
#include <cctype>
#include <pqxx/pqxx>
#include <set>
#include <sstream>
#include <cmath>

AcoesEngine::AcoesEngine(Database& database) : db(database) {}

void AcoesEngine::cadastrarAcao(
    const std::string& gatilho,
    const std::string& tipo_acao,
    const std::string& alvo,
    bool requer_confirmacao,
    bool permitido_user
) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "INSERT INTO acoes (gatilho, tipo_acao, alvo, requer_confirmacao, permitido_user, ativo)"
        "VALUES ($1, $2, $3, $4, $5, TRUE)",
        pqxx::params{gatilho, tipo_acao, alvo, requer_confirmacao, permitido_user}
    );
    txn.commit();
}


std::vector<AcaoDefinicao> AcoesEngine::listarAtivas() {
    pqxx::work txn(db.getConnection());

    auto res = txn.exec(
        "SELECT "
        "id, "
        "gatilho, "
        "COALESCE(array_to_string(palavras_chave, ','), ''), "
        "tipo_acao, "
        "alvo, "
        "requer_confirmacao, "
        "COALESCE(permitido_user, TRUE), "
        "COALESCE(descricao, ''), "
        "COALESCE(categoria, ''), "
        "COALESCE(plataforma, ''), "
        "COALESCE(parametros::text, '{}') "
        "FROM public.acoes "
        "WHERE ativo = TRUE "
        "ORDER BY id ASC"
    );

    std::vector<AcaoDefinicao> acoes;
    acoes.reserve(res.size());

    for (const auto& row : res) {
        acoes.push_back(AcaoDefinicao{
            row[0].as<long long>(),
            row[1].as<std::string>(),
            row[2].as<std::string>(),
            row[3].as<std::string>(),
            row[4].as<std::string>(),
            row[5].as<bool>(),
            row[6].as<bool>(),
            row[7].as<std::string>(),
            row[8].as<std::string>(),
            row[9].as<std::string>(),
            row[10].as<std::string>()
        });
    }

    txn.commit();
    return acoes;
}



//! Risco de falso positivo (Acentos/UTF-8), std::isalnum e tolower operam byte a byte no unsigned char não normalizando carracters UTF-8 acentudados.
std::string AcoesEngine::normalizeTexto(const std::string& texto) {
    std::string out;
    out.reserve(texto.size());

    for (unsigned char ch : texto) {
        if (std::isalnum(ch) || std::isspace(ch)) {
            out.push_back(static_cast<char>(std::tolower(ch)));
        } else {
            out.push_back(' ');
        }
    }

    std::istringstream iss(out);
    std::string word, cleaned;
    while (iss >> word) {
        if (!cleaned.empty()) cleaned.push_back(' ');
        cleaned += word;
    }
    return cleaned;
}

namespace {
std::set<std::string> tokenizar(const std::string& norm) {
    std::set<std::string> tokens;
    std::istringstream iss(norm);
    std::string tok;
    while (iss >> tok) {
        tokens.insert(tok);
    }
    return tokens;
}

//! bug residual tokens curtos ainda entram no Jaccard porque o tokenizar não filtra tok.size() >= 3.

bool contemTermoDelimitado(const std::string& texto_norm, const std::string& termo_norm) {
    if (texto_norm.empty() || termo_norm.empty() || termo_norm.size() < 3) {
        return false;
    }
    std::size_t pos = texto_norm.find(termo_norm);
    while (pos != std::string::npos) {  
        const bool inicio_ok = (pos == 0) || (texto_norm[pos - 1] == ' ');
        const std::size_t fim = pos + termo_norm.size();
        const bool fim_ok = (fim == texto_norm.size()) || (texto_norm[fim] == ' ');
        if (inicio_ok && fim_ok) {
            return true;
        }
        pos = texto_norm.find(termo_norm, pos + 1);
    }
    return false;
}

int contarPalavras(const std::string& s) {
    std::istringstream iss(s);
    int n = 0;
    std::string w;
    while (iss >> w) ++n;
    return n;
}

int bonusEspecificidade(const AcaoDefinicao& acao, const std::string& entrada_norm) {
    int score = contarPalavras(acao.gatilho) * 10;

    const bool entrada_tem_busca = 
        entrada_norm.find("pesquis") != std::string::npos ||
        entrada_norm.find("busc") != std::string::npos ||
        entrada_norm.find("procur") != std::string::npos;

    const bool gatilho_e_busca = acao.gatilho.rfind("PESQUISAR", 0) == 0;
    const bool gatilho_e_abrir = acao.gatilho.rfind("ABRIR_", 0) == 0;

    if (gatilho_e_abrir) score += 25;
    if (gatilho_e_busca && entrada_tem_busca) score += 15;
    return score;
}
} // namespace

std::vector<std::string> AcoesEngine::splitPalavrasChave(const std::string& csv) {
    std::vector<std::string> itens;
    std::string atual;

    for (const char ch : csv) {
        if (ch == ',' || ch == ';' || ch == '|') {
            const std::string norm = normalizeTexto(atual);
            if (norm.size() >= 3) {
                itens.push_back(norm);
            }
            atual.clear();
        } else {
            atual.push_back(ch);
        }
    }

    const std::string norm_final = normalizeTexto(atual);
    if (norm_final.size() >= 3) {
        itens.push_back(norm_final);
    }
    
    std::sort(itens.begin(), itens.end());
    itens.erase(std::unique(itens.begin(), itens.end()), itens.end());
    return itens;
}

double AcoesEngine::calcularSimilaridade(const std::string& frase_a, const std::string& frase_b) {
    const std::string a = normalizeTexto(frase_a);
    const std::string b = normalizeTexto(frase_b);

    if (a.empty() || b.empty()) return 0.0;
    if (a == b) return 1.0;

    const auto tok_a = tokenizar(a);
    const auto tok_b = tokenizar(b);
    if (tok_a.empty() || tok_b.empty()) {
        return 0.0;
    }

    size_t intersecao = 0;
    for (const auto& t : tok_a) {
        if (tok_b.count(t) > 0) {
            ++intersecao;
        }
    }

    const size_t uniao = tok_a.size() + tok_b.size() - intersecao;
    double score = (uniao == 0) ? 0.0 : static_cast<double>(intersecao) / static_cast<double>(uniao);

    if (b.size() >= 3 && contemTermoDelimitado(a, b)) {
        score = std::max(score, 0.75);
    } else if (a.size() >= 3 && contemTermoDelimitado(b, a)) {
        score = std::max(score, 0.65);
    }

    return std::min(1.0, score);
}

double AcoesEngine::calcularSimilaridadePalavrasChave(
    const std::string& entrada_expandida,
    const std::string& palavras_chave_csv
) {
    const auto keywords = splitPalavrasChave(palavras_chave_csv);
    if (keywords.empty()) {
        return 0.0;
    }

    const std::string entrada_norm = normalizeTexto(entrada_expandida);
    const auto tok_entrada = tokenizar(entrada_norm);
    if (tok_entrada.empty()) {
        return 0.0;
    }

    double melhor = 0.0;
    for (const auto& kw : keywords) {
        if (kw.size() < 3) continue;

        if (contemTermoDelimitado(entrada_norm, kw)) {
            const bool composta = (kw.find(' ') != std::string::npos);
            melhor = std::max(melhor, composta ? 0.95 : 0.85);
            continue;
        }
        melhor = std::max(melhor, calcularSimilaridade(entrada_norm, kw));
    }

    return melhor;
}

std::optional<AcaoMatch> AcoesEngine::resolverAcao(
    const std::string& entrada_usuario,
    const std::string& role_usuario,
    double limiar_minimo
) {
    //? Busca palavras aprendidas para enriquecer termos conhecidos pelo usuário
    std::string entrada_expandida = entrada_usuario;
    const std::string entrada_norm = normalizeTexto(entrada_usuario);
    {
        pqxx::work txn(db.getConnection());
        auto palavras = txn.exec(
            "SELECT termo, significado FROM palavras_aprendidas WHERE ativo = TRUE"
        );
        txn.commit();

        const std::string norm_entrada = normalizeTexto(entrada_usuario);
        const auto tokens_entrada = tokenizar(norm_entrada);

        for (const auto& row : palavras) {
            const std::string termo = normalizeTexto(row[0].as<std::string>());
            const std::string significado = row[1].as<std::string>();
            if (!termo.empty() && tokens_entrada.count(termo) > 0) {
                entrada_expandida += " " + significado;
            }
        }
    }

    //? Avalia ações ativas e escolhe a de maior score
    const auto acoes = listarAtivas();
    std::optional<AcaoMatch> melhor;
    
    for (const auto& acao : acoes) {
        const double s1 = calcularSimilaridade(entrada_usuario, acao.gatilho);
        const double s2 = calcularSimilaridade(entrada_expandida, acao.gatilho);
        const double s3 = acao.palavras_chave.empty() ? 0.0 : calcularSimilaridadePalavrasChave(entrada_expandida, acao.palavras_chave);
        double melhor_score_acao = std::max({s1, s2, s3});

        if (melhor_score_acao >= limiar_minimo) {
            const bool permitida = (role_usuario == "admin") || acao.permitido_user;
            if (!melhor.has_value() || melhor_score_acao > melhor->score) {
                melhor = AcaoMatch{acao, melhor_score_acao, permitida};
            } else {
                const double diff = melhor_score_acao - melhor->score;
                const bool na_faixa = std::abs(diff) <= 0.10;
                const bool vence = na_faixa
                    ? bonusEspecificidade(acao, entrada_norm) > bonusEspecificidade(melhor->acao, entrada_norm)
                    : diff > 0.0;

                if (vence) {
                    melhor = AcaoMatch{acao, melhor_score_acao, permitida};
                }
            }
        }

    }

    return melhor;
}

//! Existem inconsistências nos registros da tabela public.acoes, principalmente na utilização dos campos categoria, descricao e alvo, além de uma possível divergência no filtro por categoria.
std::vector<AcaoDefinicao> AcoesEngine::retornarRegistrosEspecificos(
    const std::string& plataforma,
    const std::string& categoria,
    const std::string& termo,
    const std::string& role_usuario,
    int limite
) {
    limite = std::clamp(limite, 1, 50);

    auto lower_ascii = [](std::string s) {
        for (char& c : s) {
            c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        }
        return s;
    };

    auto normalizar_plat = [&](const std::string& s) {
        std::string low = lower_ascii(s);
        if (low.find("yout") != std::string::npos || low.find("ytub") != std::string::npos || low == "yt") {
            return std::string("youtube");
        }
        return low;
    };

    const std::string plat_norm  = normalizar_plat(plataforma);
    const std::string cat_norm   = lower_ascii(categoria);
    const std::string termo_norm = lower_ascii(termo);

    // Se o termo contiver "yotube"/"yout" e plataforma veio vazia, infere a plataforma
    std::string plat_efetiva = plat_norm;
    if (plat_efetiva.empty()) {
        if (termo_norm.find("yout") != std::string::npos || termo_norm.find("ytub") != std::string::npos || termo_norm.find("yt") != std::string::npos) {
            plat_efetiva = "youtube";
        }
    }

    pqxx::nontransaction txn(db.getConnection());

    auto res = txn.exec(
        "WITH params AS ("
        "    SELECT "
        "        $1::text AS plat, "
        "        $2::text AS cat, "
        "        $3::text AS termo, "
        "        $4::text AS role_u, "
        "        $5::int  AS lim "
        "), "
        "base AS ("
        "    SELECT "
        "        a.id, "
        "        a.gatilho, "
        "        COALESCE(array_to_string(a.palavras_chave, ','), '') AS kw, "
        "        a.tipo_acao, "
        "        a.alvo, "
        "        a.requer_confirmacao, "
        "        COALESCE(a.permitido_user, TRUE) AS permitido_user, "
        "        a.alvo AS descricao, "
        "        a.tipo_acao AS categoria, "
        "        CASE "
        "            WHEN a.alvo ILIKE '%youtube%' OR a.gatilho ILIKE '%youtube%' OR array_to_string(a.palavras_chave, ',') ILIKE '%yt%' THEN 'youtube' "
        "            WHEN a.alvo ILIKE '%google%'  OR a.gatilho ILIKE '%google%'  THEN 'google' "
        "            WHEN a.alvo ILIKE '%github%'  OR a.gatilho ILIKE '%github%'  THEN 'github' "
        "            WHEN a.alvo ILIKE '%spotify%' OR a.gatilho ILIKE '%spotify%' THEN 'spotify' "
        "            WHEN a.alvo ILIKE '%discord%' OR a.gatilho ILIKE '%discord%' THEN 'discord' "
        "            ELSE '' "
        "        END AS plataforma, "
        "        CASE "
        "            WHEN position('{termo}' in a.alvo) > 0 THEN '{\"termo\":\"string\"}' "
        "            ELSE '{}' "
        "        END AS parametros "
        "    FROM public.acoes a "
        "    CROSS JOIN params p "
        "    WHERE a.ativo = TRUE "
        "      AND (p.role_u = 'admin' OR COALESCE(a.permitido_user, TRUE) = TRUE) "
        ") "
        "SELECT "
        "    b.id, b.gatilho, b.kw, b.tipo_acao, b.alvo, b.requer_confirmacao, "
        "    b.permitido_user, b.descricao, b.categoria, b.plataforma, b.parametros "
        "FROM base b "
        "CROSS JOIN params p "
        "WHERE "
        "    (p.plat = '' OR b.plataforma = p.plat OR lower(b.gatilho) LIKE '%' || p.plat || '%' OR lower(b.alvo) LIKE '%' || p.plat || '%') "
        "  AND ( "
        "      p.termo = '' "
        "      OR p.plat <> '' "
        "      OR lower(b.gatilho) LIKE '%' || p.termo || '%' "
        "      OR lower(b.kw) LIKE '%' || p.termo || '%' "
        "      OR lower(b.alvo) LIKE '%' || p.termo || '%' "
        "  ) "
        "ORDER BY "
        "  CASE "
        "    WHEN p.cat <> '' AND lower(b.gatilho) LIKE '%' || p.cat || '%' THEN 0 "
        "    WHEN p.cat = 'abrir' AND b.tipo_acao = 'abrir_url' AND position('{termo}' in b.alvo) = 0 THEN 1 "
        "    WHEN p.cat = 'pesquisar' AND position('{termo}' in b.alvo) > 0 THEN 1 "
        "    ELSE 2 "
        "  END, "
        "  b.id DESC "
        "LIMIT (SELECT lim FROM params)",
        pqxx::params{
            plat_efetiva,
            cat_norm,
            termo_norm,
            role_usuario,
            limite
        }
    );

    std::vector<AcaoDefinicao> acoes;
    acoes.reserve(res.size());
    for (const auto& row : res) {
        acoes.push_back(AcaoDefinicao{
            row[0].as<long long>(),
            row[1].as<std::string>(),
            row[2].as<std::string>(),
            row[3].as<std::string>(),
            row[4].as<std::string>(),
            row[5].as<bool>(),
            row[6].as<bool>(),
            row[7].as<std::string>(),
            row[8].as<std::string>(),
            row[9].as<std::string>(),
            row[10].as<std::string>()
        });
    }
    return acoes;
}