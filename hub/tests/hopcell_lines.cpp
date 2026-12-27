// A real HopCell tower and two radios, in a pretend network, for try_hopcell.py to type at.
// Built from HopCell's own program (github.com/bclml/hopcell), so the wording can't drift apart.
#include <iostream>

#include "pretend.h"

#include "hopcell/handset.h"
#include "hopcell/mesh.h"

int main() {
  if (!crypto_init()) return 1;
  Town town({"City hub", "Ana"});
  Flash settings;
  const auto show = [](const std::string& line) { std::cout << line << "\n"; };
  Handset hub(settings, town["City hub"], esp32s3_board, show);
  hub.start();
  Flash ana_settings;
  Handset ana(ana_settings, town["Ana"], esp32s3_board, [&](const std::string& s) { town.says("Ana").all.push_back(s); });
  ana.start();
  size_t shown = 0;
  const auto print_new = [&] {
    auto& all = town.says("City hub").all;
    for (; shown < all.size(); shown++) show(all[shown]);
  };

  Flash mesh_flash;
  const SigningKey key = SigningKey::generate();  // Zed, who has an ordinary MeshCore radio
  Mesh mesh(mesh_flash, key, [&](const Bytes& p) { std::cout << "@packet " << to_hex(p) << "\n"; }, [&] { return town.w.time(); });
  mesh.load();
  mesh.on_channel = [&](size_t, uint32_t stamp, const std::string& text, Mesh::Heard) { std::cout << "@heard " << stamp << " " << text << "\n"; };

  mesh.on_text = [&](const MeshContact& c, uint32_t, const std::string& text, Mesh::Heard) { std::cout << "@private " << c.name << ": " << text << "\n"; };
  mesh.on_contact = [&](const MeshContact& c, bool is_new) { if (is_new) std::cout << "@contact " << c.name << "\n"; };
  mesh.on_ack = [&](uint32_t) { std::cout << "@delivered\n"; };

  uint32_t seconds = 0;
  std::string line;
  while (std::getline(std::cin, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    const auto after = [&](const std::string& start) { return line.compare(0, start.size(), start) == 0 ? std::optional<std::string>(line.substr(start.size())) : std::nullopt; };
    if (const auto s = after("@run ")) {
      town.w.air.run(uint32_t(std::stoul(*s)));
      seconds += uint32_t(std::stoul(*s));
      hub.tick(seconds);
      ana.tick(seconds);
      mesh.tick(seconds);
      print_new();
      std::cout << "@end" << std::endl;
    } else if (const auto a = after("@ana ")) {
      ana.command(*a);
    } else if (line == "@ana?") {
      for (const auto& l : town.says("Ana").all) std::cout << "@ana " << l << "\n";
      town.says("Ana").all.clear();
    } else if (line == "@announce") {
      ana.app_connected(true);
      ana.from_app({7, 1});
    } else if (line == "@advert") {
      const Bytes p = mesh.advert("Zed", true);
      std::cout << "@packet " << to_hex(p) << "\n";
    } else if (const auto m = after("@text ")) {  // @text Ana: hello
      const size_t colon = m->find(": ");
      for (const auto& c : mesh.contacts())
        if (c.name == m->substr(0, colon)) { mesh.send_text(c.key, m->substr(colon + 2), town.w.time()); break; }
    } else if (line == "@away") {
      town.w.air.nodes.erase("tower");
    } else if (line == "@back") {
      town.w.air.nodes["tower"] = town.w.tower.get();
    } else if (const auto p = after("@hear ")) {
      mesh.receive(*from_hex(*p));
    } else if (const auto t = after("@say ")) {
      mesh.send_channel(0, "Ana", *t, town.w.time());
    } else {
      hub.command(line);
      print_new();
    }
  }
}
