import unittest
from unittest.mock import Mock

from harness.project_audit import approvals, evidence
from harness.quality import Revision


class Audit(unittest.TestCase):
    def setUp(self):
        self.policy = dict(rule="review", minimum=2, approvers=[5,6,7])
        self.rule = dict(name="review", rule_type="regular", approved=True, approvals_required=2,
                         overridden=False, approved_by=[dict(id=5,state="active"),dict(id=6,state="active")])
        self.state = dict(approval_rules_overwritten=False, rules=[self.rule])
        self.rev = Revision("refs/heads/candidate/topic", "a", "b", "t", "d")
        self.row = dict(iid=1, source_project_id=7, target_project_id=7, state="merged",
                        source_branch="candidate/topic", target_branch="main", sha="b",
                        merge_commit_sha="m", squash_commit_sha=None, author={"id":1},
                        head_pipeline=dict(id=4, project_id=7, status="success", sha="b"))
        self.api = Mock(project=7)
        self.api.head.return_value = "m"

    def test_approval_constraints(self):
        self.assertEqual(approvals(self.state, self.policy, 1), [5,6])
        for change in (dict(overridden=True),dict(approved=False),dict(approvals_required=0),
                       dict(name="unknown"),dict(rule_type="any_approver"),
                       dict(approved_by=[dict(id=5,state="active")]*2),
                       dict(approved_by=[dict(id=5,state="active"),dict(id=6,state="blocked")]),
                       dict(approved_by=[dict(id=5,state="active"),dict(id=8,state="active")])):
            with self.assertRaises(ValueError):
                approvals(dict(self.state,rules=[dict(self.rule,**change)]), self.policy, 1)
        for change in (dict(approval_rules_overwritten=True),dict(rules=[]),dict(rules=[self.rule]*2)):
            with self.assertRaises(ValueError):
                approvals(dict(self.state,**change), self.policy, 1)
        with self.assertRaises(ValueError):
            approvals(self.state, self.policy, 5)

    def test_different_candidate_and_pipeline(self):
        for change in (dict(source_project_id=8),dict(target_branch="other"),dict(iid=2),
                       dict(sha="old"),dict(state="opened"),dict(squash_commit_sha="other"),
                       dict(merge_commit_sha="other"),dict(head_pipeline=dict(self.row["head_pipeline"],sha="m")),
                       dict(head_pipeline=dict(self.row["head_pipeline"],status="failed"))):
            self.api.request.side_effect = [dict(self.row, **change)]
            with self.assertRaises(ValueError):
                evidence(self.api, 1, self.rev, "main", "m", self.policy)
        self.api.head.return_value = "new"
        self.api.request.side_effect = [self.row,self.state]
        with self.assertRaisesRegex(ValueError, "target"):
            evidence(self.api, 1, self.rev, "main", "m", self.policy)
