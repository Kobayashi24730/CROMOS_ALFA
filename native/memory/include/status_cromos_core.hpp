#pragma once
#include <string>
#include "database.hpp"

namespace cromos {
    inline std::string status_db(Database& db) {
        try {
            pqxx::work txn(db.getConnection());
            auto row = txn.exec("SELECT current_database(), current_user").one_row();
            txn.commit();
            return "online (" + row[0].as<std::string>() + " @ " + row[1].as<std::string>() + ")";  
        } catch (const std::exception& ex) {
            return std::string("offline (") + ex.what() + ")";
        }
    }
} // namespace