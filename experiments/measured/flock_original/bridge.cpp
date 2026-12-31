// Runs the Flock authors' own inference (github.com/netarch/FaultLocalization, bayesian_net.cpp, unmodified) on any
// evidence graph.  One process answers many graphs, read from stdin:
//   graphs
//   components flows settings / p_bad p_good log_prior (per setting) / sent bad first last m c1 ... cm (per flow)
// Every component is a link between two nodes of its own.  A flow's known path is its cover.  Flock keeps the first and
// last link of a path separately; a graph without such links gives -1, and two extra links that belong to every flow
// take these places.  If Flock names an extra link, it is left out of the answer.
#include "bayesian_net.h"
#include "flow.h"
#include "logdata.h"
#include "utils.h"
#include <cstdio>
#include <iostream>
#include <sstream>

int main() {
    ios::sync_with_stdio(false);
    VERBOSE = false; PATH_KNOWN = true; INPUT_FLOW_TYPE = ALL_FLOWS;
    int graphs; cin >> graphs;
    streambuf *console = cout.rdbuf();
    for (int g = 0; g < graphs; g++) {
        int C, F, S; cin >> C >> F >> S;
        vector<vector<double>> settings(S, vector<double>(3));
        for (auto &s : settings) { cin >> s[0] >> s[1] >> s[2]; s[0] = 1.0 - s[0]; }
        stringstream hush; cout.rdbuf(hush.rdbuf());
        LogData *data = new LogData();
        for (int c = 0; c < C + 2; c++) {
            int id = data->GetLinkId(Link(2 * c, 2 * c + 1));
            if (id != c) { cerr << "component ids out of order\n"; return 1; }
        }
        for (int f = 0; f < F; f++) {
            int sent, bad, a, b, m; cin >> sent >> bad >> a >> b >> m;
            if (m > MAX_PATH_LENGTH) { cerr << "path too long: " << m << "\n"; return 1; }
            Flow *flow = new Flow(0, 0, 1, 0, 1500, 0.0);
            vector<int> v(m); for (int &x : v) cin >> x;
            Path *path = new Path(v);
            flow->paths = new vector<Path *>{path};
            flow->path_taken_vector.push_back(path);
            flow->SetFirstLinkId(a < 0 ? C : a); flow->SetLastLinkId(b < 0 ? C + 1 : b);
            flow->AddSnapshot(0.5, sent, bad, 0);
            data->flows.push_back(flow);
        }
        vector<Hypothesis> said(S);
        for (int s = 0; s < S; s++) {
            BayesianNet net;
            CONSIDER_DEVICE_LINK = false;  // no component is a device, so each has the same prior
            net.SetParams(settings[s]);
            for (Flow *f : data->flows) f->ResetSnapshotCounter();
            net.SetLogData(data, 1.0, 1);
            data->forward_flows_by_link_id = data->reverse_flows_by_link_id = data->flows_by_link_id = NULL;
            net.LocalizeFailures(0.0, 1.0, said[s], 1);
        }
        cout.rdbuf(console);
        for (auto &h : said) { bool first = true; for (int c : h) { if (c >= C) continue; cout << (first ? "" : " ") << c; first = false; } cout << "\n"; }
        cout << flush;
        for (Flow *f : data->flows) { delete f->path_taken_vector[0]; delete f->paths; for (auto *x : f->snapshots) delete x; delete f; }
        data->flows.clear();
    }
}
