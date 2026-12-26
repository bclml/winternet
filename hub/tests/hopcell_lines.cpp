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
  size_t shown = 0;
  const auto print_new = [&] {
    auto& all = town.says("City hub").all;
    for (; shown < all.size(); shown++) show(all[shown]);
  };

  Flash mesh_flash;
  const SigningKey key = SigningKey::generate();
  Mesh mesh(mesh_flash, key, [&](const Bytes& p) { std::cout << "@packet " << to_hex(p) << "\n"; }, [&] { return town.w.time(); });
  mesh.load();
  mesh.on_channel = [&](size_t, uint32_t stamp, const std::string& text, Mesh::Heard) { std::cout << "@heard " << stamp << " " << text << "\n"; };

  std::string line;
  while (std::getline(std::cin, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    const auto after = [&](const std::string& start) { return line.compare(0, start.size(), start) == 0 ? std::optional<std::string>(line.substr(start.size())) : std::nullopt; };
    if (const auto s = after("@run ")) {
      town.w.air.run(uint32_t(std::stoul(*s)));
      print_new();
      std::cout << "@end" << std::endl;
    } else if (const auto a = after("@ana ")) {
      town["Ana"].command(*a);
    } else if (line == "@ana?") {
      for (const auto& l : town.says("Ana").all) std::cout << "@ana " << l << "\n";
      town.says("Ana").all.clear();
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
