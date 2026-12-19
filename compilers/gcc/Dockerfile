# C++ with the two headers that include everything compiled beforehand, which is most of the
# work for a short program. gcc only uses them with the same options, so keep those in step
# with compile_check.py; see ready_header() there. It takes the normal ones otherwise.
FROM gcc:15.2.0
RUN for header in $(find /usr/local/include/c++ -path '*/bits/stdc++.h' -o -path '*/bits/extc++.h'); do \
        g++ -O2 -std=gnu++23 -x c++-header "$header" -o "$header.new" || exit; \
    done; \
    for new in $(find /usr/local/include/c++ -name '*.h.new'); do mv "$new" "${new%.new}.gch"; done
